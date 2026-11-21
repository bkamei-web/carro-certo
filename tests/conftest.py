import os

os.environ["CARROCERTO_OFFLINE"] = "1"  # unit tests never call the Banco Central; test_rates mocks it
