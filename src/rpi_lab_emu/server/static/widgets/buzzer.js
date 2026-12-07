// Buzzer: animation + WebAudio tone (browsers need a click before audio may play).
EMU.widget("buzzer", function (dev, ctx) {
  ctx.el("rect", {x: 0, y: 0, width: 80, height: 70, rx: 4, fill: "#14532d"}, ctx.g);
  ctx.el("circle", {cx: 40, cy: 30, r: 24, fill: "#111"}, ctx.g);
  ctx.el("circle", {cx: 40, cy: 30, r: 5, fill: "#333"}, ctx.g);
  const waves = ctx.el("g", {opacity: 0}, ctx.g);
  ctx.el("path", {d: "M70 15 q10 15 0 30", stroke: "#f59e0b", "stroke-width": 3, fill: "none"}, waves);
  ctx.el("path", {d: "M80 8 q16 22 0 44", stroke: "#f59e0b", "stroke-width": 3, fill: "none"}, waves);
  ctx.el("text", {x: 40, y: 66, "text-anchor": "middle", "font-size": 9, fill: "#d1fae5"}, ctx.g).textContent = "BUZZER";
  // One toggle for the laptop speaker. Browsers only allow audio after a click, so it starts off.
  let actx = null, osc = null, gain = null, soundOn = false, last = null;
  const btn = ctx.headerButton("Sound: off", () => {
    soundOn = !soundOn;
    if (soundOn) {
      if (!actx) {
        actx = new AudioContext(); osc = actx.createOscillator(); osc.type = "square";
        gain = actx.createGain(); gain.gain.value = 0; osc.connect(gain).connect(actx.destination); osc.start();
      }
      actx.resume();
    } else if (actx) {
      gain.gain.cancelScheduledValues(actx.currentTime);
      gain.gain.setValueAtTime(0, actx.currentTime);
      actx.suspend();
    }
    btn.textContent = soundOn ? "Sound: on" : "Sound: off";
    btn.setAttribute("aria-pressed", String(soundOn));
  });
  btn.setAttribute("aria-pressed", "false");
  // for tests / troubleshooting: EMU.audio[name]() -> {on, context, gain}
  (EMU.audio = EMU.audio || {})[dev.name] = () => ({on: soundOn, context: actx ? actx.state : "none",
                                                    gain: gain ? gain.gain.value : 0});
  btn.title = "Play the buzzer through the computer's speaker (the program's GPIO state is not affected)";
  function audio() {
    const bz = last; if (!bz) return;
    let on = bz.sounding, f = bz.freq || bz.tone;
    if (bz.pwm && bz.pwm[0] < 20 && bz.type === "active") {        // slow PWM: real beeps, timed locally
      on = on && ((performance.now() / 1000 * bz.pwm[0]) % 1) < bz.pwm[1]; f = bz.tone;
    } else if (bz.pwm && bz.type === "active") { f = bz.pwm[0]; }
    waves.setAttribute("opacity", on ? 1 : 0);       // the animation shows the buzzer state even when silent
    if (!actx || !soundOn) return;
    osc.frequency.setTargetAtTime(Math.max(20, Math.min(20000, f || 2300)), actx.currentTime, 0.005);
    gain.gain.setTargetAtTime(on ? 0.08 : 0, actx.currentTime, 0.004);
  }
  ctx.every(20, audio);
  return {
    update(s) { last = s; },
    destroy() { if (actx) actx.close(); },
  };
});
