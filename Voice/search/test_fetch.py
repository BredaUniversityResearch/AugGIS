"""Tests for fetch.py, which asks the map servers. Only what it reads from an answer is tested here.

    python -m pytest Voice/search

The requests themselves are tested through test_geoserver.py and test_emodnet.py, with a
fake server, so no server is asked.
"""

import fetch


def test_a_geoserver_error_keeps_only_its_reason():
    body = """<?xml version="1.0" encoding="UTF-8"?><ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1" version="2.0.0">
  <ows:Exception exceptionCode="InvalidParameterValue" locator="bbox">
    <ows:ExceptionText>Requested bounding box contains wrong
      number of coordinates</ows:ExceptionText>
  </ows:Exception></ows:ExceptionReport>"""
    assert fetch.server_reason(body) == ": Requested bounding box contains wrong number of coordinates."
    assert fetch.server_reason("<html>Bad gateway</html>") == "."
    java = "<ows:ExceptionText>java.lang.IllegalArgumentException: Unknown layer</ows:ExceptionText>"
    assert fetch.server_reason(java) == ": Unknown layer."


def test_a_geoserver_error_reason_reads_an_ampersand_as_one():
    body = ("<ServiceExceptionReport><ServiceException>Error for URL "
            "https://example.org/ows?REQUEST=GetMap&amp;FORMAT=image/png</ServiceException></ServiceExceptionReport>")
    assert fetch.server_reason(body) == ": Error for URL https://example.org/ows?REQUEST=GetMap&FORMAT=image/png."


def test_a_wms_1_1_1_error_keeps_only_its_reason():
    body = """<?xml version="1.0" encoding="UTF-8"?><ServiceExceptionReport version="1.1.1">
  <ServiceException code="LayerNotDefined" locator="layers">
      Could not find layer nothing
  </ServiceException></ServiceExceptionReport>"""
    assert fetch.server_reason(body) == ": Could not find layer nothing."
