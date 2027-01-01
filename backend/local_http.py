from http.server import BaseHTTPRequestHandler


class LocalHandler(BaseHTTPRequestHandler):
    def finish_response(self, body):
        # A polling client may time out before headers or body reach it.
        try:
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            self.close_connection = True
