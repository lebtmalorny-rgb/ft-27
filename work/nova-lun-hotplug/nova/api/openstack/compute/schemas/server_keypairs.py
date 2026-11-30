
create = {
    "type": "object",
    "properties": {
        "keypair": {
            "type": "object",
            "properties": {
                "public_key": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 8192,
                },
            },
            "required": ["public_key"],
            "additionalProperties": False,
        },
    },
    "required": ["keypair"],
    "additionalProperties": False,
}

create_response = {
    "type": "null",
}