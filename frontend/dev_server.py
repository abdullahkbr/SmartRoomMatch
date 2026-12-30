"""Serve the frontend for development, telling browsers never to cache."""

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer


class NoCacheHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store, max-age=0")
        super().end_headers()


class DevServer(ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = True


if __name__ == "__main__":
    server = DevServer(("127.0.0.1", 5500), NoCacheHandler)
    print("Serving the frontend at http://127.0.0.1:5500 (no caching)")
    server.serve_forever()
