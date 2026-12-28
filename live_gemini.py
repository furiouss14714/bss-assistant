"""Persistent Gemini Live screen stream used while BSS screen access is enabled."""
import asyncio
import base64
import json
import queue
import threading
import time

import websockets


class GeminiLiveScreen:
    def __init__(self, api_key, on_status, on_answer):
        self.api_key = api_key
        self.on_status = on_status
        self.on_answer = on_answer
        self.items = queue.Queue(maxsize=8)
        self.ready = threading.Event()
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self._thread_main, daemon=True)
        self.thread.start()

    def send_frame(self, jpeg_bytes):
        if self.stopping.is_set() or not jpeg_bytes:
            return
        item = ("frame", jpeg_bytes)
        try:
            self.items.put_nowait(item)
        except queue.Full:
            # Drop the oldest queued frame so the stream always catches up to the live screen.
            try:
                old = self.items.get_nowait()
                if old[0] == "question":
                    self.items.put_nowait(old)
                    return
            except (queue.Empty, queue.Full):
                return
            try:
                self.items.put_nowait(item)
            except queue.Full:
                pass

    def ask(self, question, source="chat"):
        if not self.ready.is_set() or self.stopping.is_set():
            return False
        try:
            self.items.put_nowait(("question", question, source))
            return True
        except queue.Full:
            return False

    def stop(self):
        self.stopping.set()
        self.ready.clear()
        try:
            self.items.put_nowait(("stop",))
        except queue.Full:
            try:
                self.items.get_nowait()
                self.items.put_nowait(("stop",))
            except (queue.Empty, queue.Full):
                pass

    def _thread_main(self):
        asyncio.run(self._run())

    async def _run(self):
        url = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key=" + self.api_key
        while not self.stopping.is_set():
            try:
                self.on_status("Connecting to Gemini Live screen stream…")
                async with websockets.connect(url, max_size=8 * 1024 * 1024, ping_interval=20, ping_timeout=20) as ws:
                    await ws.send(json.dumps({"setup": {
                        "model": "models/gemini-live-1",
                        "responseModalities": ["TEXT"],
                        "systemInstruction": {"parts": [{"text": "You are a concise Bee Swarm Simulator (BSS) Roblox game companion. A live video stream of the user's Roblox BSS window is continuously available to you. Answer text questions using the latest stream state. Identify only details actually visible. Never claim to control the game. Keep replies to 2 or 3 short sentences, about 60 words maximum, unless the user asks for more."}]}
                    }}))
                    setup = json.loads(await asyncio.wait_for(ws.recv(), timeout=20))
                    if "setupComplete" not in setup:
                        raise RuntimeError("Gemini Live did not confirm its setup: " + str(setup)[:400])
                    self.ready.set()
                    self.on_status("Gemini Live is watching the allowed screen · up to 1 frame/second")
                    sender = asyncio.create_task(self._send_loop(ws))
                    receiver = asyncio.create_task(self._receive_loop(ws))
                    done, pending = await asyncio.wait((sender, receiver), return_when=asyncio.FIRST_COMPLETED)
                    for task in pending:
                        task.cancel()
                    for task in done:
                        error = task.exception()
                        if error:
                            raise error
            except Exception as exc:
                self.ready.clear()
                if not self.stopping.is_set():
                    self.on_status("Gemini Live stream unavailable · " + str(exc)[:160])
                    await asyncio.sleep(4)
            finally:
                self.ready.clear()

    async def _send_loop(self, ws):
        while not self.stopping.is_set():
            try:
                item = await asyncio.to_thread(self.items.get, True, 0.25)
            except queue.Empty:
                continue
            if item[0] == "stop":
                await ws.close()
                return
            if item[0] == "question":
                _, question, source = item
                await ws.send(json.dumps({"realtimeInput": {"text": question}}))
                self._pending_source = source
            elif item[0] == "frame":
                now = time.monotonic()
                wait = 1.0 - (now - getattr(self, "_last_sent", 0.0))
                if wait > 0:
                    await asyncio.sleep(wait)
                self._last_sent = time.monotonic()
                await ws.send(json.dumps({"realtimeInput": {"video": {
                    "data": base64.b64encode(item[1]).decode("ascii"),
                    "mimeType": "image/jpeg"
                }}}))

    async def _receive_loop(self, ws):
        response_text = []
        while not self.stopping.is_set():
            data = json.loads(await ws.recv())
            server_content = data.get("serverContent", {})
            model_turn = server_content.get("modelTurn", {})
            for part in model_turn.get("parts", []):
                if part.get("text"):
                    response_text.append(part["text"])
            if server_content.get("turnComplete"):
                answer = "".join(response_text).strip()
                response_text.clear()
                if answer:
                    self.on_answer(answer, getattr(self, "_pending_source", "chat"))

