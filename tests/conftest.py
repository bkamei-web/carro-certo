import os

os.environ["CARROCERTO_OFFLINE"] = "1"  # unit tests never call the Banco Central; test_rates mocks it
# Tests always run on the synthetic bootstrap in regression mode: the production defaults
# (CARROCERTO_SYNTHETIC=0, VALUATION_MODE=median) must never leak into tests.
os.environ["CARROCERTO_SYNTHETIC"] = "1"
os.environ["CARROCERTO_VALUATION_MODE"] = "regression"
os.environ["CARROCERTO_LISTINGS_COLLECT"] = "daily"
