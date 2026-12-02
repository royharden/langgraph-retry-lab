"""Deny network access for every test, including imports and graph execution."""

import os
import socket

os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"
os.environ["LANGCHAIN_TRACING"] = "false"
os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"


def deny_network(*args, **kwargs):
    raise AssertionError("network is forbidden in this synthetic lab")


# Session process only; this conftest loads before test module imports.
socket.socket.connect = deny_network
socket.socket.connect_ex = deny_network
socket.socket.bind = deny_network
socket.create_connection = deny_network
socket.getaddrinfo = deny_network
