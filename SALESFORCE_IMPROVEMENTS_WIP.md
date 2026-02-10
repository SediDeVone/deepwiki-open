# Salesforce Documentation Improvements - Work in Progress

This document tracks the implementation progress of recommendations for improving DeepWiki's handling of large Salesforce projects.

## Status Legend
- [ ] Not Started
- [🔄] In Progress
- [✅] Completed

---

## 1. Scalability Improvements

### 1.1 Increase MAX_CONCURRENT for Parallel Page Generation
- **File**: `/src/app/[owner]/[repo]/page.tsx`
- **Current**: `MAX_CONCURRENT = 1`
- **Target**: `MAX_CONCURRENT = 5`
- **Status**: [✅] Completed
- **Rationale**: Allow parallel page generation to reduce documentation time from 8-15+ hours to 2-3 hours for large projects

### 1.2 Implement Batch Processing for Page Content
- **Status**: [ ] Not Started
- **Rationale**: Reduce WebSocket connection overhead by batching requests

---

## 2. RAG Pipeline Improvements

### 2.1 Increase Token Limit for Large Files
- **File**: `/api/rag.py`
- **Current**: `MAX_INPUT_TOKENS = 7500`
- **Target**: `MAX_INPUT_TOKENS = 12000`
- **Status**: [✅] Completed
- **Rationale**: Prevent truncation of large Apex classes

### 2.2 Implement Apex-Aware Chunking
- **File**: `/api/apex_splitter.py` (new), `/api/data_pipeline.py`
- **Current**: Character-based splitting at 2000 chars
- **Target**: Method/class boundary-aware splitting for Apex files
- **Status**: [✅] Completed
- **Rationale**: Preserve method integrity during chunking
- **Implementation**: Created ApexAwareTextSplitter class that:
  - Recognizes Apex annotations (@AuraEnabled, @future, @InvocableMethod, etc.)
  - Extracts method boundaries using regex patterns
  - Preserves class/trigger headers in each chunk
  - Falls back to character-based splitting for non-Apex files

### 2.3 Increase Retriever Top-K Results
- **File**: `/api/config/embedder.json`
- **Current**: `top_k: 15`
- **Target**: `top_k: 30`
- **Status**: [✅] Completed
- **Rationale**: Capture more cross-references in complex Salesforce architectures

---

## 3. Caching Improvements

### 3.1 Include File Filters in Cache Keys
- **File**: `/api/api.py`
- **Current**: Cache key ignores `excludedDirs`, `includedFiles`, `isComprehensive`
- **Target**: Include all filter parameters in cache key hash
- **Status**: [✅] Completed
- **Rationale**: Prevent serving stale cached documentation when filters change

### 3.2 Implement Incremental Updates
- **Status**: [ ] Not Started
- **Rationale**: Only regenerate affected pages when files change

---

## 4. Salesforce-Specific Enhancements

### 4.1 Expand File Type Recognition
- **File**: `/src/app/[owner]/[repo]/page.tsx`
- **Current Extensions**: `.cls`, `.trigger`
- **Target Extensions**: Add `.page`, `.component`, `.cmp`, `.app`, `.evt`, `.intf`, `.tokens`, `.auradoc`, `.object`, `.field`, `.flow`, `.workflow`, `.permissionset`, `.profile`, `.layout`, `-meta.xml`
- **Status**: [✅] Completed
- **Rationale**: Comprehensive Salesforce metadata coverage

### 4.2 Add Apex-Aware Parsing
- **Status**: [ ] Not Started
- **Target Features**:
  - Recognize `@AuraEnabled`, `@future`, `@InvocableMethod` annotations
  - Parse trigger context variables
  - Identify SOQL/SOSL queries
  - Understand governor limit implications

### 4.3 Create Salesforce-Specific Prompts
- **File**: `/api/prompts.py`
- **Status**: [✅] Completed
- **Target**: Custom prompts understanding governor limits, bulkification, trigger frameworks
- **Implementation**: Added three new prompts:
  - `SALESFORCE_RAG_SYSTEM_PROMPT`: Comprehensive Apex/LWC/Aura knowledge
  - `SALESFORCE_DEEP_RESEARCH_PROMPT`: Architecture patterns, governor limits, security
  - `SALESFORCE_WIKI_PAGE_PROMPT`: Documentation guidelines for all Salesforce component types

### 4.4 Build Dependency Graph
- **File**: `/api/salesforce_dependency_graph.py` (new)
- **Status**: [✅] Completed
- **Target**: Map relationships between Apex classes, triggers, test classes, and metadata
- **Implementation**: Created comprehensive dependency graph builder that:
  - Identifies 14 Salesforce component types (Apex, LWC, Aura, VF, Flows, Objects, etc.)
  - Extracts class instantiations, static method calls, extends/implements
  - Parses SOQL queries to identify SObject references
  - Links test classes to their tested classes
  - Maps triggers to their SObjects
  - Tracks LWC/Aura Apex controller dependencies
  - Provides `get_related_components()` for finding related code

---

## 5. Deep Research Improvements

### 5.1 Increase Research Iteration Cap
- **File**: `/src/components/Ask.tsx`
- **Current**: `forceComplete = researchIteration >= 5`
- **Target**: `forceComplete = researchIteration >= 10`
- **Status**: [✅] Completed
- **Rationale**: Allow deeper exploration for complex architecture questions

---

## Implementation Log

| Date | Change | Commit Hash |
|------|--------|-------------|
| | | |

---

## Notes

- All changes should maintain backward compatibility
- Each change should be tested before committing
- Performance impact should be measured where applicable
