"""Run the real application against the fake OpenAI API, for browser and telemetry checks.

This lives outside the application on purpose: the shipped image has no way to change the
upstream address.
"""

import uvicorn

from app import config
from app.main import create_app
from tests.mock_openai import start_in_background

if __name__ == "__main__":
    config.OPENAI_BASE_URL = start_in_background()
    uvicorn.run(create_app(), host="0.0.0.0", port=8080, access_log=False)
