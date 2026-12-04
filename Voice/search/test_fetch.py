"""Tests for what fetch.py reads from a map server's error answer."""

import pytest

import fetch

OWS_REPORT = """<?xml version="1.0" encoding="UTF-8"?><ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1" version="2.0.0">
  <ows:Exception exceptionCode="InvalidParameterValue" locator="bbox">
    <ows:ExceptionText>Requested bounding box contains wrong
      number of coordinates</ows:ExceptionText>
  </ows:Exception></ows:ExceptionReport>"""

WMS_1_1_1_REPORT = """<?xml version="1.0" encoding="UTF-8"?><ServiceExceptionReport version="1.1.1">
  <ServiceException code="LayerNotDefined" locator="layers">
      Could not find layer nothing
  </ServiceException></ServiceExceptionReport>"""

ESCAPED_URL = ("<ServiceExceptionReport><ServiceException>Error for URL "
               "https://example.org/ows?REQUEST=GetMap&amp;FORMAT=image/png</ServiceException></ServiceExceptionReport>")


@pytest.mark.parametrize("body, reason", [
    (OWS_REPORT, ": Requested bounding box contains wrong number of coordinates."),
    (WMS_1_1_1_REPORT, ": Could not find layer nothing."),
    ("<ows:ExceptionText>java.lang.IllegalArgumentException: Unknown layer</ows:ExceptionText>", ": Unknown layer."),
    (ESCAPED_URL, ": Error for URL https://example.org/ows?REQUEST=GetMap&FORMAT=image/png."),
    ("<html>Bad gateway</html>", "."),
])
def test_server_reason(body, reason):
    assert fetch.server_reason(body) == reason
