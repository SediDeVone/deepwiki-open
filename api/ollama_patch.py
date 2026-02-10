from typing import Sequence, List
from copy import deepcopy
from tqdm import tqdm
import logging
import adalflow as adal
from adalflow.core.types import Document
from adalflow.core.component import DataComponent
import requests
import os

# Configure logging
from api.logging_config import setup_logging

setup_logging()
logger = logging.getLogger(__name__)

# Maximum characters to send to Ollama embedding model
# nomic-embed-text has ~8192 token context, roughly 4 chars per token = ~32000 chars
# Using a conservative limit to avoid context length errors
MAX_OLLAMA_EMBED_CHARS = 6000

class OllamaModelNotFoundError(Exception):
    """Custom exception for when Ollama model is not found"""
    pass

def check_ollama_model_exists(model_name: str, ollama_host: str = None) -> bool:
    """
    Check if an Ollama model exists before attempting to use it.
    
    Args:
        model_name: Name of the model to check
        ollama_host: Ollama host URL, defaults to localhost:11434
        
    Returns:
        bool: True if model exists, False otherwise
    """
    if ollama_host is None:
        ollama_host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
    
    try:
        # Remove /api prefix if present and add it back
        if ollama_host.endswith('/api'):
            ollama_host = ollama_host[:-4]
        
        response = requests.get(f"{ollama_host}/api/tags", timeout=5)
        if response.status_code == 200:
            models_data = response.json()
            available_models = [model.get('name', '').split(':')[0] for model in models_data.get('models', [])]
            model_base_name = model_name.split(':')[0]  # Remove tag if present
            
            is_available = model_base_name in available_models
            if is_available:
                logger.info(f"Ollama model '{model_name}' is available")
            else:
                logger.warning(f"Ollama model '{model_name}' is not available. Available models: {available_models}")
            return is_available
        else:
            logger.warning(f"Could not check Ollama models, status code: {response.status_code}")
            return False
    except requests.exceptions.RequestException as e:
        logger.warning(f"Could not connect to Ollama to check models: {e}")
        return False
    except Exception as e:
        logger.warning(f"Error checking Ollama model availability: {e}")
        return False

class OllamaDocumentProcessor(DataComponent):
    """
    Process documents for Ollama embeddings by processing one document at a time.
    Adalflow Ollama Client does not support batch embedding, so we need to process each document individually.
    
    This processor also handles text truncation to avoid exceeding Ollama's context length limits.
    """
    def __init__(self, embedder: adal.Embedder, max_chars: int = MAX_OLLAMA_EMBED_CHARS) -> None:
        super().__init__()
        self.embedder = embedder
        self.max_chars = max_chars

    def _truncate_text(self, text: str, file_path: str = "unknown") -> str:
        """
        Truncate text to fit within Ollama's context length limit.
        
        Args:
            text: The text to potentially truncate
            file_path: File path for logging purposes
            
        Returns:
            Truncated text if necessary, otherwise original text
        """
        if len(text) <= self.max_chars:
            return text
        
        # Truncate and add indicator
        truncated = text[:self.max_chars]
        
        # Try to truncate at a natural boundary (newline or space)
        last_newline = truncated.rfind('\n', self.max_chars - 500, self.max_chars)
        if last_newline > self.max_chars - 500:
            truncated = truncated[:last_newline]
        else:
            last_space = truncated.rfind(' ', self.max_chars - 100, self.max_chars)
            if last_space > self.max_chars - 100:
                truncated = truncated[:last_space]
        
        logger.warning(f"Truncated document '{file_path}' from {len(text)} to {len(truncated)} chars for Ollama embedding")
        return truncated + "\n... [truncated]"

    def __call__(self, documents: Sequence[Document]) -> Sequence[Document]:
        output = deepcopy(documents)
        logger.info(f"Processing {len(output)} documents individually for Ollama embeddings")

        successful_docs = []
        expected_embedding_size = None
        truncated_count = 0

        for i, doc in enumerate(tqdm(output, desc="Processing documents for Ollama embeddings")):
            try:
                file_path = getattr(doc, 'meta_data', {}).get('file_path', f'document_{i}') if doc.meta_data else f'document_{i}'
                
                # Truncate text if it exceeds the maximum length
                original_text = doc.text or ""
                text_to_embed = self._truncate_text(original_text, file_path)
                
                if len(text_to_embed) < len(original_text):
                    truncated_count += 1
                
                if not text_to_embed.strip():
                    logger.warning(f"Document '{file_path}' has empty text after processing, skipping")
                    continue
                
                # Get embedding for a single document
                result = self.embedder(input=text_to_embed)
                if result.data and len(result.data) > 0:
                    embedding = result.data[0].embedding

                    # Validate embedding size consistency
                    if expected_embedding_size is None:
                        expected_embedding_size = len(embedding)
                        logger.info(f"Expected embedding size set to: {expected_embedding_size}")
                    elif len(embedding) != expected_embedding_size:
                        logger.warning(f"Document '{file_path}' has inconsistent embedding size {len(embedding)} != {expected_embedding_size}, skipping")
                        continue

                    # Assign the embedding to the document
                    output[i].vector = embedding
                    successful_docs.append(output[i])
                else:
                    logger.warning(f"Failed to get embedding for document '{file_path}', skipping")
            except Exception as e:
                file_path = getattr(doc, 'meta_data', {}).get('file_path', f'document_{i}') if doc.meta_data else f'document_{i}'
                error_msg = str(e)
                
                # Check for context length error and provide helpful message
                if 'context length' in error_msg.lower() or 'input length' in error_msg.lower():
                    logger.error(f"Document '{file_path}' exceeds Ollama context length even after truncation. Text length: {len(doc.text or '')} chars. Consider reducing chunk_size in embedder config.")
                else:
                    logger.error(f"Error processing document '{file_path}': {e}, skipping")

        if truncated_count > 0:
            logger.info(f"Truncated {truncated_count} documents to fit Ollama context length")
        logger.info(f"Successfully processed {len(successful_docs)}/{len(output)} documents with consistent embeddings")
        return successful_docs