import json
from threading import Thread
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import unittest

from receiptgate.server import Handler, load_examples


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(2)

    def get(self, path):
        with urlopen(self.url+path, timeout=3) as r:
            return r.read(), r.headers

    def post(self, obj):
        request = Request(self.url+"/api/evaluate", data=json.dumps(obj).encode(),
                          headers={"Content-Type":"application/json"})
        with urlopen(request, timeout=3) as r:
            return json.loads(r.read())

    def test_html_and_assets(self):
        body, headers = self.get("/")
        self.assertIn(b"Before an agent says", body)
        self.assertEqual(headers.get_content_type(), "text/html")
        self.assertIn("default-src", headers["Content-Security-Policy"])
        for path in ["/app.js", "/style.css"]:
            self.assertTrue(self.get(path)[0])

    def test_examples(self):
        examples = json.loads(self.get("/api/examples")[0])["examples"]
        self.assertEqual(len(examples), 7)
        self.assertEqual(examples[0]["id"], "confirmed")

    def test_gate_from_http(self):
        examples = load_examples()
        expected = {"confirmed":"ALLOW", "accepted_only":"HOLD", "wrong_target":"BLOCK",
                    "stale_state":"HOLD", "unknown":"HOLD", "replay":"BLOCK", "reversed":"BLOCK"}
        for ex in examples:
            with self.subTest(example=ex["id"]):
                self.assertEqual(self.post(ex["snapshot"])["decision"]["verdict"], expected[ex["id"]])

    def test_benchmark_endpoint(self):
        b = json.loads(self.get("/api/benchmark")[0])
        self.assertEqual(b["case_count"], 152)
        self.assertNotIn("cases", b)

    def test_wrong_content_type_rejected(self):
        req = Request(self.url+"/api/evaluate",data=b"x",headers={"Content-Type":"text/plain"})
        with self.assertRaises(HTTPError) as cm:
            urlopen(req,timeout=3)
        self.assertEqual(cm.exception.code,415)

    def test_malformed_json_rejected(self):
        req = Request(self.url+"/api/evaluate",data=b"{",headers={"Content-Type":"application/json"})
        with self.assertRaises(HTTPError) as cm:
            urlopen(req,timeout=3)
        self.assertEqual(cm.exception.code,400)

    def test_size_limit(self):
        req = Request(self.url+"/api/evaluate",data=b" "*100001,headers={"Content-Type":"application/json"})
        with self.assertRaises(HTTPError) as cm:
            urlopen(req,timeout=3)
        self.assertEqual(cm.exception.code,413)
