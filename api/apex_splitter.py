"""
Apex-aware text splitter for Salesforce code files.

This module provides a custom text splitter that respects Apex method and class
boundaries when chunking .cls and .trigger files, improving RAG retrieval quality
for Salesforce documentation generation.
"""

import re
import logging
from typing import List, Tuple, Optional
from adalflow.core.types import Document

logger = logging.getLogger(__name__)

# Apex annotation patterns
APEX_ANNOTATIONS = [
    r'@AuraEnabled',
    r'@future',
    r'@InvocableMethod',
    r'@InvocableVariable',
    r'@isTest',
    r'@testSetup',
    r'@TestVisible',
    r'@RemoteAction',
    r'@ReadOnly',
    r'@Deprecated',
    r'@SuppressWarnings',
    r'@RestResource',
    r'@HttpGet',
    r'@HttpPost',
    r'@HttpPut',
    r'@HttpDelete',
    r'@HttpPatch',
]

# Pattern to match Apex method signatures
APEX_METHOD_PATTERN = re.compile(
    r'(?:(?:' + '|'.join(APEX_ANNOTATIONS) + r')\s*(?:\([^)]*\))?\s*)*'  # Optional annotations
    r'(?:(?:public|private|protected|global)\s+)?'  # Access modifier
    r'(?:(?:static|virtual|abstract|override|testMethod|webservice)\s+)*'  # Other modifiers
    r'(?:[\w<>\[\],\s]+)\s+'  # Return type
    r'(\w+)\s*\([^)]*\)\s*\{',  # Method name and parameters
    re.MULTILINE | re.IGNORECASE
)

# Pattern to match Apex class/interface declarations
APEX_CLASS_PATTERN = re.compile(
    r'(?:(?:public|private|protected|global)\s+)?'
    r'(?:(?:virtual|abstract|with\s+sharing|without\s+sharing|inherited\s+sharing)\s+)*'
    r'(?:class|interface|enum)\s+(\w+)',
    re.MULTILINE | re.IGNORECASE
)

# Pattern to match trigger declarations
APEX_TRIGGER_PATTERN = re.compile(
    r'trigger\s+(\w+)\s+on\s+(\w+)\s*\(',
    re.MULTILINE | re.IGNORECASE
)


def find_matching_brace(text: str, start_pos: int) -> int:
    """
    Find the position of the closing brace that matches the opening brace at start_pos.
    
    Args:
        text: The source code text
        start_pos: Position of the opening brace '{'
        
    Returns:
        Position of the matching closing brace, or -1 if not found
    """
    if start_pos >= len(text) or text[start_pos] != '{':
        return -1
    
    depth = 0
    in_string = False
    string_char = None
    in_comment = False
    in_multiline_comment = False
    i = start_pos
    
    while i < len(text):
        char = text[i]
        
        # Handle string literals
        if not in_comment and not in_multiline_comment:
            if char in ('"', "'") and (i == 0 or text[i-1] != '\\'):
                if not in_string:
                    in_string = True
                    string_char = char
                elif char == string_char:
                    in_string = False
                    string_char = None
        
        # Handle comments
        if not in_string:
            if not in_comment and not in_multiline_comment:
                if i + 1 < len(text):
                    if text[i:i+2] == '//':
                        in_comment = True
                    elif text[i:i+2] == '/*':
                        in_multiline_comment = True
            elif in_comment and char == '\n':
                in_comment = False
            elif in_multiline_comment and i + 1 < len(text) and text[i:i+2] == '*/':
                in_multiline_comment = False
                i += 1
        
        # Count braces only outside strings and comments
        if not in_string and not in_comment and not in_multiline_comment:
            if char == '{':
                depth += 1
            elif char == '}':
                depth -= 1
                if depth == 0:
                    return i
        
        i += 1
    
    return -1


def extract_apex_methods(text: str) -> List[Tuple[int, int, str]]:
    """
    Extract method boundaries from Apex code.
    
    Args:
        text: The Apex source code
        
    Returns:
        List of tuples (start_pos, end_pos, method_name)
    """
    methods = []
    
    for match in APEX_METHOD_PATTERN.finditer(text):
        method_name = match.group(1)
        # Find the opening brace
        brace_pos = match.end() - 1
        if brace_pos < len(text) and text[brace_pos] == '{':
            end_pos = find_matching_brace(text, brace_pos)
            if end_pos != -1:
                # Include any annotations/comments before the method
                start_pos = match.start()
                # Look backwards for annotations
                search_start = max(0, start_pos - 500)
                prefix = text[search_start:start_pos]
                for annotation in APEX_ANNOTATIONS:
                    pattern = re.compile(rf'({annotation}\s*(?:\([^)]*\))?\s*)$', re.IGNORECASE)
                    ann_match = pattern.search(prefix)
                    if ann_match:
                        start_pos = search_start + ann_match.start()
                
                methods.append((start_pos, end_pos + 1, method_name))
    
    return methods


def split_apex_code(text: str, chunk_size: int = 2000, chunk_overlap: int = 200) -> List[str]:
    """
    Split Apex code into chunks that respect method boundaries.
    
    Args:
        text: The Apex source code
        chunk_size: Target size for each chunk
        chunk_overlap: Overlap between chunks
        
    Returns:
        List of code chunks
    """
    if len(text) <= chunk_size:
        return [text]
    
    methods = extract_apex_methods(text)
    
    if not methods:
        # No methods found, fall back to character-based splitting
        return split_by_character(text, chunk_size, chunk_overlap)
    
    chunks = []
    current_chunk = ""
    last_end = 0
    
    # Add class/trigger header to first chunk
    class_match = APEX_CLASS_PATTERN.search(text)
    trigger_match = APEX_TRIGGER_PATTERN.search(text)
    
    header_end = 0
    if class_match:
        # Find the opening brace of the class
        brace_pos = text.find('{', class_match.end())
        if brace_pos != -1:
            header_end = brace_pos + 1
    elif trigger_match:
        # Find the opening brace of the trigger
        brace_pos = text.find('{', trigger_match.end())
        if brace_pos != -1:
            header_end = brace_pos + 1
    
    if header_end > 0:
        current_chunk = text[:header_end].strip()
        last_end = header_end
    
    for start, end, method_name in methods:
        method_text = text[start:end].strip()
        
        # If adding this method would exceed chunk size, save current chunk
        if current_chunk and len(current_chunk) + len(method_text) + 2 > chunk_size:
            chunks.append(current_chunk)
            # Start new chunk with overlap (include class header context)
            if header_end > 0:
                current_chunk = text[:header_end].strip() + "\n\n// ... (continued)\n\n"
            else:
                current_chunk = ""
        
        # Add any code between last method and this one
        if start > last_end:
            between_code = text[last_end:start].strip()
            if between_code:
                if current_chunk:
                    current_chunk += "\n\n" + between_code
                else:
                    current_chunk = between_code
        
        # Add the method
        if current_chunk:
            current_chunk += "\n\n" + method_text
        else:
            current_chunk = method_text
        
        last_end = end
    
    # Add any remaining code after the last method
    if last_end < len(text):
        remaining = text[last_end:].strip()
        if remaining:
            if current_chunk:
                current_chunk += "\n\n" + remaining
            else:
                current_chunk = remaining
    
    # Add the final chunk
    if current_chunk:
        chunks.append(current_chunk)
    
    return chunks if chunks else [text]


def split_by_character(text: str, chunk_size: int, chunk_overlap: int) -> List[str]:
    """
    Fall back to character-based splitting for non-Apex files or files without methods.
    
    Args:
        text: The source code text
        chunk_size: Target size for each chunk
        chunk_overlap: Overlap between chunks
        
    Returns:
        List of text chunks
    """
    if len(text) <= chunk_size:
        return [text]
    
    chunks = []
    start = 0
    
    while start < len(text):
        end = start + chunk_size
        
        if end >= len(text):
            chunks.append(text[start:])
            break
        
        # Try to find a good break point (newline)
        break_point = text.rfind('\n', start + chunk_size - chunk_overlap, end)
        if break_point == -1 or break_point <= start:
            break_point = end
        
        chunks.append(text[start:break_point])
        start = break_point - chunk_overlap
        
        # Ensure we make progress
        if start <= 0:
            start = break_point
    
    return chunks


def is_apex_file(file_path: str) -> bool:
    """
    Check if a file is an Apex source file.
    
    Args:
        file_path: Path to the file
        
    Returns:
        True if the file is an Apex file (.cls or .trigger)
    """
    if not file_path:
        return False
    lower_path = file_path.lower()
    return lower_path.endswith('.cls') or lower_path.endswith('.trigger')


class ApexAwareTextSplitter:
    """
    A text splitter that uses Apex-aware splitting for Salesforce files
    and falls back to character-based splitting for other files.
    """
    
    def __init__(self, split_by: str = "character", chunk_size: int = 2000, chunk_overlap: int = 200):
        """
        Initialize the Apex-aware text splitter.
        
        Args:
            split_by: Splitting method for non-Apex files (default: "character")
            chunk_size: Target size for each chunk
            chunk_overlap: Overlap between chunks
        """
        self.split_by = split_by
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        logger.info(f"ApexAwareTextSplitter initialized with chunk_size={chunk_size}, chunk_overlap={chunk_overlap}")
    
    def __call__(self, documents: List[Document]) -> List[Document]:
        """
        Split documents into chunks, using Apex-aware splitting for Apex files.
        
        Args:
            documents: List of Document objects to split
            
        Returns:
            List of Document objects after splitting
        """
        result = []
        
        for doc in documents:
            file_path = doc.meta_data.get("file_path", "") if doc.meta_data else ""
            text = doc.text or ""
            
            if not text:
                continue
            
            # Use Apex-aware splitting for Apex files
            if is_apex_file(file_path):
                logger.debug(f"Using Apex-aware splitting for: {file_path}")
                chunks = split_apex_code(text, self.chunk_size, self.chunk_overlap)
            else:
                # Use standard character-based splitting for other files
                chunks = split_by_character(text, self.chunk_size, self.chunk_overlap)
            
            # Create new documents for each chunk
            for i, chunk in enumerate(chunks):
                new_meta = dict(doc.meta_data) if doc.meta_data else {}
                new_meta["chunk_index"] = i
                new_meta["total_chunks"] = len(chunks)
                
                new_doc = Document(
                    text=chunk,
                    meta_data=new_meta,
                    id=f"{doc.id}_chunk_{i}" if doc.id else None
                )
                result.append(new_doc)
        
        logger.info(f"Split {len(documents)} documents into {len(result)} chunks")
        return result
