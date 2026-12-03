"""Test package. The developer's .env must not change the results: create_app() loads .env without overriding
variables that are already set, so the key the API checks is fixed here as "not set". A test that needs a key sets
it itself with mock.patch.dict."""
import os

os.environ["ADMIN_TOKEN"] = ""
os.environ["AI17_ALLOWED_HOSTS"] = "testserver"  # FastAPI's TestClient sends Host: testserver
