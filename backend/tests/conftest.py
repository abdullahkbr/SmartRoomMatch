"""Test-suite setup.

Rate limiting is configured to keep its counters in the application's
PostgreSQL database (RATE_LIMIT_BACKEND). Tests must never write to that
database, so the suite runs the limiters in memory unless a test says
otherwise (a test that needs the database store opts in explicitly, against a
throwaway database). This runs before any test module imports the app.
"""

import os

os.environ.setdefault("RATE_LIMIT_BACKEND", "memory")
