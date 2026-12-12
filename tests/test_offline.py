"""No test reaches the network: tests/conftest.py makes a request to any address but this machine's fail the test."""
import urllib.request

import pytest


def test_a_request_to_the_network_fails_the_test():
    with pytest.raises(AssertionError, match="a test asked the network"):
        urllib.request.urlopen("https://ai-gateway.test/")
