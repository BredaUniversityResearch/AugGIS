"""The one error every download step raises: a layer that cannot be downloaded, and why.

It has a file of its own so that the files that only convert (colours.py, convert.py,
group.py, picture.py) and the file that asks the map servers (fetch.py) can all raise it
without importing each other. app.py turns it into the answer:

    raise Refused(422, "Nothing from Wind Farms lies in this region.")
    ->  422 {"error": "Nothing from Wind Farms lies in this region."}
"""


class Refused(Exception):
    """A layer that cannot be downloaded, with the HTTP status and a sentence saying why."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message
