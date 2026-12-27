"""The addresses of the bill routes, in one place.

A module of its own because both the size gate (limits.py) and the error
replies (errors.py) need them, and limits.py already imports errors.py.
"""
UPLOAD_PATH = "/api/v1/bills/upload"
EXTRACT_PATH = "/api/v1/bills/extract"
CHECK_PATH = "/api/v1/bills/check"
COMPLAINT_PATH = "/api/v1/bills/complaint"

# The routes that receive a bill file in a form field named "file".
FILE_PATHS = frozenset({UPLOAD_PATH, EXTRACT_PATH})

# The routes that receive the corrected bill as JSON (CheckRequest). They share
# one size limit and one way to explain a wrong field.
CORRECTED_BILL_PATHS = frozenset({CHECK_PATH, COMPLAINT_PATH})
