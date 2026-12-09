/**
 * Gemini Live bidirectional audio client for CobraVoz.
 */
window.CobraVoiceClient = (() => {
  let ws = null;
  let audioCtx = null;
  let mediaStream = null;
  let workletNode = null;
  let nextPlayTime = 0;
  let active = false;

  function wsUrl(path) {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    return `${proto}//${location.host}${path}`;
  }

  function playPcm24k(arrayBuffer) {
    if (!audioCtx) return;
    const int16 = new Int16Array(arrayBuffer);
    const float32 = new Float32Array(int16.length);
    for (let i = 0; i < int16.length; i++) {
      float32[i] = int16[i] / 0x8000;
    }
    const buffer = audioCtx.createBuffer(1, float32.length, 24000);
    buffer.copyToChannel(float32, 0);
    const src = audioCtx.createBufferSource();
    src.buffer = buffer;
    src.connect(audioCtx.destination);
    const now = audioCtx.currentTime;
    if (nextPlayTime < now) nextPlayTime = now;
    src.start(nextPlayTime);
    nextPlayTime += buffer.duration;
  }

  async function start(handlers) {
    if (active) return;
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      handlers.onError("Tu navegador no soporta captura de micrófono. Usa la barra de texto.");
      return;
    }

    try {
      audioCtx = new AudioContext({ sampleRate: 16000 });
      await audioCtx.audioWorklet.addModule("/static/audio-processor.js?v=4");
      mediaStream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, sampleRate: 16000, echoCancellation: true, noiseSuppression: true },
      });
    } catch (err) {
      await stop();
      handlers.onError("No se pudo abrir el micrófono: " + (err.message || err));
      return;
    }

    ws = new WebSocket(wsUrl("/ws/voice"));
    ws.binaryType = "arraybuffer";
    active = true;

    ws.onmessage = (event) => {
      if (event.data instanceof ArrayBuffer) {
        playPcm24k(event.data);
        return;
      }
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === "voice_ready") handlers.onReady(msg);
        else if (msg.type === "transcript_user") handlers.onTranscriptUser(msg.text);
        else if (msg.type === "transcript_ai") handlers.onTranscriptAi(msg.text);
        else if (msg.type === "voice_unavailable" || msg.type === "voice_error") {
          handlers.onError(msg.message);
          stop().then(() => handlers.onStopped());
        }
      } catch (_) {}
    };

    ws.onopen = () => {
      if (!audioCtx || !mediaStream) return;
      const source = audioCtx.createMediaStreamSource(mediaStream);
      workletNode = new AudioWorkletNode(audioCtx, "pcm-capture-processor");
      workletNode.port.onmessage = (e) => {
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(e.data);
        }
      };
      source.connect(workletNode);
    };

    ws.onclose = () => {
      if (active) {
        stop().then(() => handlers.onStopped());
      }
    };
  }

  async function stop() {
    active = false;
    nextPlayTime = 0;
    if (workletNode) {
      workletNode.disconnect();
      workletNode = null;
    }
    if (mediaStream) {
      mediaStream.getTracks().forEach((t) => t.stop());
      mediaStream = null;
    }
    if (audioCtx) {
      await audioCtx.close().catch(() => {});
      audioCtx = null;
    }
    if (ws) {
      try { ws.close(); } catch (_) {}
      ws = null;
    }
  }

  function isActive() {
    return active;
  }

  return { start, stop, isActive };
})();
