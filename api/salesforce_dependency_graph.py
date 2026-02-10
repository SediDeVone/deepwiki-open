"""
Salesforce Dependency Graph Builder

This module analyzes Salesforce codebases to build a dependency graph that maps
relationships between Apex classes, triggers, test classes, and metadata files.
This helps improve documentation quality by understanding component relationships.
"""

import re
import os
import logging
from typing import Dict, List, Set, Optional, Tuple
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger(__name__)


class SalesforceComponentType(Enum):
    """Types of Salesforce components."""
    APEX_CLASS = "apex_class"
    APEX_TRIGGER = "apex_trigger"
    APEX_TEST = "apex_test"
    LWC = "lwc"
    AURA = "aura"
    VISUALFORCE_PAGE = "visualforce_page"
    VISUALFORCE_COMPONENT = "visualforce_component"
    FLOW = "flow"
    CUSTOM_OBJECT = "custom_object"
    CUSTOM_FIELD = "custom_field"
    PERMISSION_SET = "permission_set"
    PROFILE = "profile"
    METADATA = "metadata"
    UNKNOWN = "unknown"


@dataclass
class SalesforceComponent:
    """Represents a Salesforce component in the dependency graph."""
    name: str
    file_path: str
    component_type: SalesforceComponentType
    dependencies: Set[str] = field(default_factory=set)
    dependents: Set[str] = field(default_factory=set)
    annotations: List[str] = field(default_factory=list)
    sobjects_referenced: Set[str] = field(default_factory=set)
    apex_methods: List[str] = field(default_factory=list)
    is_test_class: bool = False
    test_classes: Set[str] = field(default_factory=set)  # For non-test classes, which test classes cover them
    classes_tested: Set[str] = field(default_factory=set)  # For test classes, which classes they test


@dataclass
class DependencyGraph:
    """The complete dependency graph for a Salesforce project."""
    components: Dict[str, SalesforceComponent] = field(default_factory=dict)
    sobject_to_triggers: Dict[str, List[str]] = field(default_factory=dict)
    sobject_to_classes: Dict[str, List[str]] = field(default_factory=dict)
    class_to_tests: Dict[str, List[str]] = field(default_factory=dict)
    
    def add_component(self, component: SalesforceComponent):
        """Add a component to the graph."""
        self.components[component.name] = component
    
    def add_dependency(self, from_component: str, to_component: str):
        """Add a dependency relationship."""
        if from_component in self.components:
            self.components[from_component].dependencies.add(to_component)
        if to_component in self.components:
            self.components[to_component].dependents.add(from_component)
    
    def get_component(self, name: str) -> Optional[SalesforceComponent]:
        """Get a component by name."""
        return self.components.get(name)
    
    def get_all_dependencies(self, component_name: str, visited: Set[str] = None) -> Set[str]:
        """Get all transitive dependencies of a component."""
        if visited is None:
            visited = set()
        
        if component_name in visited:
            return set()
        
        visited.add(component_name)
        component = self.components.get(component_name)
        if not component:
            return set()
        
        all_deps = set(component.dependencies)
        for dep in component.dependencies:
            all_deps.update(self.get_all_dependencies(dep, visited))
        
        return all_deps
    
    def to_dict(self) -> Dict:
        """Convert the graph to a dictionary for serialization."""
        return {
            "components": {
                name: {
                    "name": comp.name,
                    "file_path": comp.file_path,
                    "component_type": comp.component_type.value,
                    "dependencies": list(comp.dependencies),
                    "dependents": list(comp.dependents),
                    "annotations": comp.annotations,
                    "sobjects_referenced": list(comp.sobjects_referenced),
                    "apex_methods": comp.apex_methods,
                    "is_test_class": comp.is_test_class,
                    "test_classes": list(comp.test_classes),
                    "classes_tested": list(comp.classes_tested)
                }
                for name, comp in self.components.items()
            },
            "sobject_to_triggers": self.sobject_to_triggers,
            "sobject_to_classes": self.sobject_to_classes,
            "class_to_tests": self.class_to_tests
        }


# Regex patterns for Salesforce code analysis
PATTERNS = {
    # Class/Interface declaration
    "class_declaration": re.compile(
        r'(?:public|private|global)\s+(?:virtual|abstract|with\s+sharing|without\s+sharing|inherited\s+sharing)?\s*'
        r'(?:class|interface)\s+(\w+)',
        re.IGNORECASE
    ),
    
    # Trigger declaration
    "trigger_declaration": re.compile(
        r'trigger\s+(\w+)\s+on\s+(\w+)\s*\(',
        re.IGNORECASE
    ),
    
    # Class instantiation
    "class_instantiation": re.compile(
        r'new\s+(\w+)\s*\(',
        re.IGNORECASE
    ),
    
    # Static method calls
    "static_method_call": re.compile(
        r'(\w+)\.(\w+)\s*\(',
        re.IGNORECASE
    ),
    
    # Variable declarations with type
    "variable_declaration": re.compile(
        r'(?:public|private|protected|global)?\s*(?:static|final|transient)?\s*(\w+(?:<[\w,\s<>]+>)?)\s+\w+\s*[;=]',
        re.IGNORECASE
    ),
    
    # Method parameters
    "method_parameters": re.compile(
        r'\(\s*(?:final\s+)?(\w+(?:<[\w,\s<>]+>)?)\s+\w+',
        re.IGNORECASE
    ),
    
    # SOQL queries
    "soql_query": re.compile(
        r'\[\s*SELECT\s+.+?\s+FROM\s+(\w+)',
        re.IGNORECASE | re.DOTALL
    ),
    
    # Annotations
    "annotations": re.compile(
        r'@(\w+)(?:\s*\([^)]*\))?',
        re.IGNORECASE
    ),
    
    # Test class indicator
    "is_test": re.compile(
        r'@isTest',
        re.IGNORECASE
    ),
    
    # Test method
    "test_method": re.compile(
        r'(?:@isTest|testMethod)',
        re.IGNORECASE
    ),
    
    # Extends/Implements
    "extends_implements": re.compile(
        r'(?:extends|implements)\s+([\w,\s]+?)(?:\s*\{|$)',
        re.IGNORECASE
    ),
    
    # LWC import
    "lwc_import": re.compile(
        r"import\s+\w+\s+from\s+['\"]@salesforce/apex/(\w+)\.(\w+)['\"]",
        re.IGNORECASE
    ),
    
    # Aura controller
    "aura_controller": re.compile(
        r'controller\s*=\s*["\'](\w+)["\']',
        re.IGNORECASE
    ),
}

# Standard Salesforce classes to exclude from dependencies
STANDARD_CLASSES = {
    'String', 'Integer', 'Long', 'Double', 'Decimal', 'Boolean', 'Date', 'DateTime', 'Time',
    'Id', 'Blob', 'Object', 'List', 'Set', 'Map', 'System', 'Database', 'Test', 'Assert',
    'Schema', 'Type', 'JSON', 'Math', 'Limits', 'UserInfo', 'URL', 'PageReference',
    'ApexPages', 'Messaging', 'Http', 'HttpRequest', 'HttpResponse', 'RestRequest',
    'RestResponse', 'RestContext', 'Crypto', 'EncodingUtil', 'Pattern', 'Matcher',
    'Exception', 'DmlException', 'QueryException', 'NullPointerException',
    'Comparable', 'Iterable', 'Iterator', 'Queueable', 'Schedulable', 'Batchable',
    'Database.Batchable', 'Database.Stateful', 'Database.AllowsCallouts',
    'void', 'null', 'true', 'false', 'this', 'super'
}


def determine_component_type(file_path: str, content: str = None) -> SalesforceComponentType:
    """Determine the type of Salesforce component based on file path and content."""
    lower_path = file_path.lower()
    
    if lower_path.endswith('.cls'):
        if content and PATTERNS["is_test"].search(content):
            return SalesforceComponentType.APEX_TEST
        return SalesforceComponentType.APEX_CLASS
    elif lower_path.endswith('.trigger'):
        return SalesforceComponentType.APEX_TRIGGER
    elif lower_path.endswith('.page'):
        return SalesforceComponentType.VISUALFORCE_PAGE
    elif lower_path.endswith('.component') and 'aura' not in lower_path:
        return SalesforceComponentType.VISUALFORCE_COMPONENT
    elif '.cmp' in lower_path or '.app' in lower_path or '.evt' in lower_path or '/aura/' in lower_path:
        return SalesforceComponentType.AURA
    elif '/lwc/' in lower_path:
        return SalesforceComponentType.LWC
    elif lower_path.endswith('.flow') or lower_path.endswith('.flow-meta.xml'):
        return SalesforceComponentType.FLOW
    elif lower_path.endswith('.object') or lower_path.endswith('.object-meta.xml'):
        return SalesforceComponentType.CUSTOM_OBJECT
    elif lower_path.endswith('.field') or lower_path.endswith('.field-meta.xml'):
        return SalesforceComponentType.CUSTOM_FIELD
    elif lower_path.endswith('.permissionset') or lower_path.endswith('.permissionset-meta.xml'):
        return SalesforceComponentType.PERMISSION_SET
    elif lower_path.endswith('.profile') or lower_path.endswith('.profile-meta.xml'):
        return SalesforceComponentType.PROFILE
    elif '-meta.xml' in lower_path:
        return SalesforceComponentType.METADATA
    
    return SalesforceComponentType.UNKNOWN


def extract_class_name(file_path: str) -> str:
    """Extract the class/component name from a file path."""
    basename = os.path.basename(file_path)
    # Remove extension
    name = basename.rsplit('.', 1)[0]
    # Remove -meta suffix if present
    if name.endswith('-meta'):
        name = name[:-5]
    return name


def analyze_apex_file(file_path: str, content: str) -> SalesforceComponent:
    """Analyze an Apex class or trigger file and extract dependencies."""
    name = extract_class_name(file_path)
    component_type = determine_component_type(file_path, content)
    
    component = SalesforceComponent(
        name=name,
        file_path=file_path,
        component_type=component_type,
        is_test_class=(component_type == SalesforceComponentType.APEX_TEST)
    )
    
    # Extract annotations
    for match in PATTERNS["annotations"].finditer(content):
        annotation = match.group(1)
        if annotation not in component.annotations:
            component.annotations.append(annotation)
    
    # Extract trigger object
    if component_type == SalesforceComponentType.APEX_TRIGGER:
        trigger_match = PATTERNS["trigger_declaration"].search(content)
        if trigger_match:
            sobject = trigger_match.group(2)
            component.sobjects_referenced.add(sobject)
    
    # Extract class instantiations
    for match in PATTERNS["class_instantiation"].finditer(content):
        class_name = match.group(1)
        if class_name not in STANDARD_CLASSES:
            component.dependencies.add(class_name)
    
    # Extract static method calls
    for match in PATTERNS["static_method_call"].finditer(content):
        class_name = match.group(1)
        if class_name not in STANDARD_CLASSES and class_name != name:
            component.dependencies.add(class_name)
    
    # Extract extends/implements
    for match in PATTERNS["extends_implements"].finditer(content):
        classes = match.group(1).split(',')
        for cls in classes:
            cls = cls.strip()
            if cls and cls not in STANDARD_CLASSES:
                component.dependencies.add(cls)
    
    # Extract SOQL objects
    for match in PATTERNS["soql_query"].finditer(content):
        sobject = match.group(1)
        component.sobjects_referenced.add(sobject)
    
    # For test classes, try to identify which classes they test
    if component.is_test_class:
        # Look for class instantiations and method calls that might indicate tested classes
        for dep in component.dependencies:
            if not dep.endswith('Test') and not dep.endswith('_Test'):
                component.classes_tested.add(dep)
    
    return component


def analyze_lwc_file(file_path: str, content: str) -> SalesforceComponent:
    """Analyze a Lightning Web Component file."""
    # Get component name from directory
    parts = file_path.split(os.sep)
    lwc_index = -1
    for i, part in enumerate(parts):
        if part == 'lwc':
            lwc_index = i
            break
    
    if lwc_index >= 0 and lwc_index + 1 < len(parts):
        name = parts[lwc_index + 1]
    else:
        name = extract_class_name(file_path)
    
    component = SalesforceComponent(
        name=name,
        file_path=file_path,
        component_type=SalesforceComponentType.LWC
    )
    
    # Extract Apex controller imports
    for match in PATTERNS["lwc_import"].finditer(content):
        apex_class = match.group(1)
        component.dependencies.add(apex_class)
    
    return component


def analyze_aura_file(file_path: str, content: str) -> SalesforceComponent:
    """Analyze an Aura component file."""
    # Get component name from directory
    parts = file_path.split(os.sep)
    aura_index = -1
    for i, part in enumerate(parts):
        if part == 'aura':
            aura_index = i
            break
    
    if aura_index >= 0 and aura_index + 1 < len(parts):
        name = parts[aura_index + 1]
    else:
        name = extract_class_name(file_path)
    
    component = SalesforceComponent(
        name=name,
        file_path=file_path,
        component_type=SalesforceComponentType.AURA
    )
    
    # Extract Apex controller
    for match in PATTERNS["aura_controller"].finditer(content):
        apex_class = match.group(1)
        component.dependencies.add(apex_class)
    
    return component


def build_dependency_graph(file_contents: Dict[str, str]) -> DependencyGraph:
    """
    Build a dependency graph from a dictionary of file paths to contents.
    
    Args:
        file_contents: Dictionary mapping file paths to their contents
        
    Returns:
        DependencyGraph object containing all components and their relationships
    """
    graph = DependencyGraph()
    
    # First pass: create all components
    for file_path, content in file_contents.items():
        component_type = determine_component_type(file_path, content)
        
        if component_type == SalesforceComponentType.UNKNOWN:
            continue
        
        if component_type in (SalesforceComponentType.APEX_CLASS, 
                              SalesforceComponentType.APEX_TEST,
                              SalesforceComponentType.APEX_TRIGGER):
            component = analyze_apex_file(file_path, content)
        elif component_type == SalesforceComponentType.LWC:
            component = analyze_lwc_file(file_path, content)
        elif component_type == SalesforceComponentType.AURA:
            component = analyze_aura_file(file_path, content)
        else:
            component = SalesforceComponent(
                name=extract_class_name(file_path),
                file_path=file_path,
                component_type=component_type
            )
        
        graph.add_component(component)
        
        # Track SObject relationships
        if component_type == SalesforceComponentType.APEX_TRIGGER:
            for sobject in component.sobjects_referenced:
                if sobject not in graph.sobject_to_triggers:
                    graph.sobject_to_triggers[sobject] = []
                graph.sobject_to_triggers[sobject].append(component.name)
        elif component_type in (SalesforceComponentType.APEX_CLASS, SalesforceComponentType.APEX_TEST):
            for sobject in component.sobjects_referenced:
                if sobject not in graph.sobject_to_classes:
                    graph.sobject_to_classes[sobject] = []
                graph.sobject_to_classes[sobject].append(component.name)
    
    # Second pass: resolve dependencies and build relationships
    for name, component in graph.components.items():
        for dep_name in component.dependencies:
            if dep_name in graph.components:
                graph.add_dependency(name, dep_name)
        
        # Link test classes to their tested classes
        if component.is_test_class:
            for tested_class in component.classes_tested:
                if tested_class in graph.components:
                    graph.components[tested_class].test_classes.add(name)
                    if tested_class not in graph.class_to_tests:
                        graph.class_to_tests[tested_class] = []
                    graph.class_to_tests[tested_class].append(name)
    
    logger.info(f"Built dependency graph with {len(graph.components)} components")
    return graph


def get_related_components(graph: DependencyGraph, component_name: str, max_depth: int = 2) -> Dict[str, List[str]]:
    """
    Get all components related to a given component within a certain depth.
    
    Args:
        graph: The dependency graph
        component_name: Name of the component to find relations for
        max_depth: Maximum depth to traverse
        
    Returns:
        Dictionary with 'dependencies', 'dependents', 'test_classes', 'tested_by'
    """
    result = {
        "dependencies": [],
        "dependents": [],
        "test_classes": [],
        "classes_tested": [],
        "same_sobject_triggers": [],
        "same_sobject_classes": []
    }
    
    component = graph.get_component(component_name)
    if not component:
        return result
    
    # Direct dependencies and dependents
    result["dependencies"] = list(component.dependencies)
    result["dependents"] = list(component.dependents)
    result["test_classes"] = list(component.test_classes)
    result["classes_tested"] = list(component.classes_tested)
    
    # Find components that work with the same SObjects
    for sobject in component.sobjects_referenced:
        if sobject in graph.sobject_to_triggers:
            for trigger in graph.sobject_to_triggers[sobject]:
                if trigger != component_name and trigger not in result["same_sobject_triggers"]:
                    result["same_sobject_triggers"].append(trigger)
        if sobject in graph.sobject_to_classes:
            for cls in graph.sobject_to_classes[sobject]:
                if cls != component_name and cls not in result["same_sobject_classes"]:
                    result["same_sobject_classes"].append(cls)
    
    return result
