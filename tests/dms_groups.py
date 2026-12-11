"""The groups and lists document control no longer ships, for a test that writes an organization of its own over dms: its two
groups, and the grants that gave them the module's two access classes (in the older key, which a test of an invented
organization may still use)."""

GROUPS = [
    {"id": "document-controller", "name": "Document controller", "description": "Reviews and approves controlled documents for use."},
    {"id": "document-author", "name": "Document author", "description": "Writes and revises controlled documents."},
]
GRANTS = {
    "everyone": {"read": ["documents", "document-spaces"]},
    "document-controller": {"write": ["documents", "document-spaces"], "read": ["documents", "document-spaces"]},
    "document-author": {"write": ["documents"], "read": ["documents"]},
}
