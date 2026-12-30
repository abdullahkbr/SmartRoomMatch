"""Expire unpaid Safepay orders that ran out of time (finding S-4), once."""

import logging

from app.services.order_expiry import sweep_once

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(sweep_once())
