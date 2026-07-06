import http.server
import socketserver
import os

PORT = 8080
DIR = os.path.dirname(os.path.abspath(__file__))

class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=DIR, **kwargs)

    def log_message(self, format, *args):
        pass  # silence access logs

with socketserver.TCPServer(("", PORT), Handler) as httpd:
    print(f"Dashboard server running on port {PORT}")
    httpd.serve_forever()
