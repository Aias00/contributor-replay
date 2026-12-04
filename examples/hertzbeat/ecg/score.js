// R peaks fall at integer positions. Sound and the playhead share the Web Audio clock.
window.createPulseScore = function (context) {
  const chords = [
    [50, 53, 57, 60], [46, 50, 53, 57], [53, 57, 60, 64], [48, 52, 55, 59]
  ];
  const hz = midi => 440 * 2 ** ((midi - 69) / 12);
  const divisions = 8;
  // Minimum activity for the four offbeat melody notes, indexed by phase + 4.
  const thresholds = [1, .64, .24, 1, 1, 1, .40, .64];
  const voices = new Map();
  let bus = null, timer = null, view, seconds, origin, originTime, nextStep;

  function note(time, length, pitch, gain, type, endPitch = pitch) {
    const voice = context.createOscillator(), envelope = context.createGain();
    voice.type = type;
    voice.frequency.setValueAtTime(pitch, time);
    if (endPitch !== pitch) voice.frequency.exponentialRampToValueAtTime(endPitch, time + length * .48);
    envelope.gain.setValueAtTime(.0001, time);
    envelope.gain.exponentialRampToValueAtTime(gain, time + .009);
    envelope.gain.exponentialRampToValueAtTime(.0001, time + length);
    voice.connect(envelope).connect(bus);
    voices.set(voice, time);
    voice.onended = () => { voices.delete(voice); voice.disconnect(); envelope.disconnect(); };
    voice.start(time);
    voice.stop(time + length + .01);
  }

  const energy = index => Math.sqrt(view.periods[index].commits.length / view.peak);
  function soundStep(step, time) {
    const i = Math.round(step / divisions);
    const phase = step - i * divisions; // -4..3, with the R peak at zero
    const chord = chords[Math.floor(i / 2) % chords.length];
    const active = view.periods[i].commits.length > 0;
    const level = energy(i);
    // Keep the soft underlying pulse between 1/3 and 1/2 second at all four speeds.
    const stride = seconds > 2 ? 1 : seconds > 1 ? 2 : 4;
    if (step % stride === 0) {
      const pitch = hz(chord[step % (stride * 2) === 0 ? 1 : 2] + 12);
      note(time, .20, pitch, active ? .038 : .018, "sine");
    }
    if (!active) return;

    const adjacent = Math.min(view.last, Math.max(0, i + Math.sign(phase)));
    const blend = Math.abs(phase) / divisions;
    const strength = level * (1 - blend) + energy(adjacent) * blend;
    const length = Math.min(.75, seconds * .48);
    if (phase === 0) {
      note(time, Math.min(.28, length), 116 + 28 * level, .16 + .1 * level, "sine", 48);
      note(time, seconds * .82, hz(chord[0] - 12), .12, "triangle");
      note(time, length, hz(chord[Math.round(level * 3)] + 12), .085, "sine");
    } else if (phase === 1) {
      note(time, length * .34, 88, .09, "sine", 55);
      if (view.periods[i].newPeople.size) note(time, length, hz(chord[2] + 24), .05, "sine");
    } else {
      const threshold = thresholds[phase + 4];
      if (strength > threshold) {
        const gain = Math.min(.065, (strength - threshold) * .19);
        if (gain > .001) note(time, length * .78, hz(chord[(phase + 4) % 4] + 12), gain, "triangle");
      }
    }
  }

  function positionAt(time) {
    return Math.min(view.last, origin + Math.max(0, time - originTime) / seconds);
  }
  function schedule() {
    if (context.state !== "running") return;
    const now = context.currentTime;
    // Queue a short phrase ahead. After a long stall, skip expired notes instead of bunching them.
    nextStep = Math.max(nextStep, Math.ceil((origin + (now - originTime - .012) / seconds) * divisions));
    while (nextStep <= view.last * divisions) {
      const time = originTime + (nextStep / divisions - origin) * seconds;
      if (time > now + .32) break;
      soundStep(nextStep++, Math.max(time, now));
    }
    if (nextStep > view.last * divisions) { clearInterval(timer); timer = null; }
  }
  function arm() {
    clearInterval(timer);
    timer = setInterval(schedule, 30);
    schedule();
  }
  function reset() {
    clearInterval(timer);
    timer = null;
    if (!bus) return;
    const old = bus;
    bus = null;
    old.gain.setTargetAtTime(0, context.currentTime, .012);
    window.setTimeout(() => old.disconnect(), 100);
    voices.clear();
  }
  function start(position, series, periodSeconds) {
    reset();
    bus = context.createGain();
    bus.gain.value = .65;
    bus.connect(context.destination);
    view = series;
    origin = position;
    originTime = context.currentTime + .018;
    seconds = periodSeconds;
    nextStep = Math.ceil(position * divisions - .00001);
    arm();
  }
  function setTempo(periodSeconds) {
    if (!bus || seconds === periodSeconds) return;
    const now = context.currentTime;
    // Keep sounding notes and their tails. Only replace notes queued under the old tempo.
    for (const [voice, time] of voices) if (time > now) voice.stop(now);
    if (now >= originTime) {
      origin = positionAt(now);
      originTime = now;
      nextStep = Math.floor(origin * divisions) + 1;
    } else {
      nextStep = Math.ceil(origin * divisions - .00001);
    }
    seconds = periodSeconds;
    arm();
  }
  return {start, reset, setTempo, get active() { return bus !== null; },
    position: () => positionAt(context.currentTime)};
};
