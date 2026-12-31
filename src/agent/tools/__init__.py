"""Tool contracts exposed to the agent model.

Implementations live in the backend. The agent package only defines requests;
backend policy decides which requests are available and dispatches them.
"""

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "start_unit_test",
            "description": "Start the currently selected unit test only when the learner explicitly asks to take it now. Do not use for questions about a test or future intentions.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_chat_history",
            "description": "Search or page through this course conversation, including older messages.",
            "parameters": {"type": "object", "properties": {
                "query": {"type": "string", "maxLength": 200},
                "offset": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            }, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_teaching_history",
            "description": "Search or page through onboarding and interactive lesson exchanges in this course.",
            "parameters": {"type": "object", "properties": {
                "query": {"type": "string", "maxLength": 200},
                "offset": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            }, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_graph",
            "description": "Read the published topic graph for the selected course document.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_db",
            "description": "Read source passages from the selected document. Provide a query to find relevant passages, or chunk_ids to read specific passages.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "minLength": 1, "maxLength": 1000},
                    "chunk_ids": {"type": "array", "items": {"type": "string", "maxLength": 100}, "minItems": 1, "maxItems": 8},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 8},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_user_path",
            "description": "Read this chat's learning progress for the selected document.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_roadmap_file",
            "description": "Read this chat's roadmap file for the selected document, if one has been created.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_log",
            "description": "Read this chat's learning log for the selected document, if one has been created.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_user_path",
            "description": "Record evidence-based topic scores after the learner demonstrates understanding in their own answer or work.",
            "parameters": {
                "type": "object",
                "properties": {
                    "event": {"type": "string", "minLength": 1, "maxLength": 500},
                    "topic_updates": {
                        "type": "array", "maxItems": 50,
                        "items": {
                            "type": "object",
                            "properties": {
                                "node_id": {"type": "string", "minLength": 1, "maxLength": 200},
                                "score": {"type": "integer", "minimum": 0, "maximum": 100},
                                "evidence": {"type": "string", "maxLength": 500},
                            },
                            "required": ["node_id", "score", "evidence"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["event", "topic_updates"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_learning_scope",
            "description": "Set a learner-requested course cutoff. Read the graph first, choose the last atom they want in table-of-contents order, and exclude every later atom from their roadmap.",
            "parameters": {
                "type": "object",
                "properties": {
                    "include_through_node_id": {"type": "string", "minLength": 1, "maxLength": 200},
                    "reason": {"type": "string", "minLength": 1, "maxLength": 300},
                },
                "required": ["include_through_node_id", "reason"],
                "additionalProperties": False,
            },
        },
    },
]

__all__ = ["TOOL_DEFINITIONS"]
