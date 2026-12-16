"""Keep test runs from creating an account database in the project's instance/ folder."""

import os
import tempfile

os.environ.setdefault("NATAL_INSTANCE", tempfile.mkdtemp(prefix="natal-test-"))
