import logging
from threading import Event

from app.config import publishing_enabled, validate_runtime_config
from app.services.publishing import run_forever

if __name__ == "__main__":
    validate_runtime_config()
    if publishing_enabled():
        run_forever()
    else:
        logging.warning("Publishing disabled. Restart with PUBLISHING_ENABLED=true to publish.")
        Event().wait()
