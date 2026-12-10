/**
 * CobraVoz bidirectional audio client.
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

  function formatMicError(err) {
    const name = err && err.name ? err.name : "";
    if (name === "NotAllowedError" || name === "PermissionDeniedError" || name === "SecurityError") {
      return (
        "El navegador bloqueó el micrófono. Si la estás abriendo dentro del visor integrado del editor, " +
        "ábrela directamente en Chrome o Edge y habilita Micrófono → Permitir en el candado junto a la URL."
      );
    }
    if (name === "NotFoundError" || name === "DevicesNotFoundError") {
      return "No se detectó ningún micrófono conectado en este equipo.";
    }
    return "No se pudo abrir el micrófono: " + (err && err.message ? err.message : err);
  }

  async function requestMicStream() {
    try {
      return await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
      });
    } catch (err) {
      if (err && (err.name === "OverconstrainedError" || err.name === "ConstraintNotSatisfiedError")) {
        return await navigator.mediaDevices.getUserMedia({ audio: true });
      }
      throw err;
    }
  }

  async function start(handlers) {
    if (active) return;
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      handlers.onError("Tu navegador no soporta captura de micrófono. Usa la barra de texto.");
      return;
    }

    try {
      // Request mic permission immediately on the user gesture before creating AudioContext.
      mediaStream = await requestMicStream();
      audioCtx = new AudioContext({ sampleRate: 16000 });
      if (audioCtx.state === "suspended") {
        await audioCtx.resume();
      }
      await audioCtx.audioWorklet.addModule("/static/audio-processor.js?v=8");
    } catch (err) {
      await stop();
      handlers.onError(formatMicError(err));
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
