import os

# Keep the test suite independent of developer credentials and production data.
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["JWT_SECRET"] = "unit-test-only-secret-for-local-authentication"
