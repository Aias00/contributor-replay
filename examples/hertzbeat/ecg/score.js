// Score the ECG on its own time axis. Each R peak is at an integer position.
window.createPulseScore = function (context) {
  const sections = [
    [50, 53, 57, 60], // Dm7
    [46, 50, 53, 57], // Bbmaj7
    [53, 57, 60, 64], // Fmaj7
    [48, 52, 55, 59]  // Cmaj7
  ];
  const hz = midi => 440 * 2 ** ((midi - 69) / 12);
  const divisions = 8;
  let bus = null, nextStep = null;

  function note(time, length, pitch, gain, type, endPitch = pitch) {
    const voice = context.createOscillator();
    const envelope = context.createGain();
    voice.type = type;
    voice.frequency.setValueAtTime(pitch, time);
    if (endPitch !== pitch) voice.frequency.exponentialRampToValueAtTime(endPitch, time + length * .48);
    envelope.gain.setValueAtTime(.0001, time);
    envelope.gain.exponentialRampToValueAtTime(gain, time + .009);
    envelope.gain.exponentialRampToValueAtTime(.0001, time + length);
    voice.connect(envelope).connect(bus);
    voice.onended = () => { voice.disconnect(); envelope.disconnect(); };
    voice.start(time);
    voice.stop(time + length + .01);
  }

  function soundStep(step, view, time, secondsPerPeriod) {
    const i = Math.round(step / divisions);
    const period = view.periods[i];
    if (!period.commits.length) return;
    const offset = step - i * divisions; // -4..3 relative to the R peak
    const activity = Math.sqrt(period.commits.length / view.peak);
    const chord = sections[i % sections.length];
    const duration = Math.min(.55, secondsPerPeriod * .22);
    if (offset === 0) {
      note(time, duration * .68, 116 + 28 * activity, .18 + .1 * activity, "sine", 48);
      note(time, duration, hz(chord[0] - 12), .12, "triangle");
      note(time, duration, hz(chord[Math.round(activity * 3)] + 12), .095, "sine");
    } else if (offset === 1) {
      note(time, duration * .40, 88, .10, "sine", 55);
      if (period.newPeople.size) {
        note(time, duration, hz(chord[2] + 24), .055, "sine");
      }
    } else if ((offset === -2 && activity >= .33) ||
               (offset === 2 && activity >= .52) ||
               (Math.abs(offset) === 3 && activity >= .75)) {
      const degree = (offset + 4) % chord.length;
      note(time, duration * .65, hz(chord[degree] + 12), .065, "triangle");
    }
  }

  function reset() {
    nextStep = null;
    if (!bus) return;
    // Fade already scheduled notes before attaching the next transport position.
    const old = bus;
    bus = null;
    old.gain.setTargetAtTime(0, context.currentTime, .009);
    window.setTimeout(() => old.disconnect(), 90);
  }
  function follow(position, view, secondsPerPeriod) {
    if (context.state !== "running") { reset(); return; }
    if (!bus) {
      bus = context.createGain();
      bus.gain.value = .65;
      bus.connect(context.destination);
    }
    const first = Math.ceil(position * divisions - .00001);
    // Drop missed subdivisions after a slow frame instead of playing a burst.
    nextStep = Math.max(nextStep ?? first, first);
    const now = context.currentTime;
    const until = Math.min(view.last, position + .12 / secondsPerPeriod);
    while (nextStep <= until * divisions + .00001) {
      const delay = Math.max(0, (nextStep / divisions - position) * secondsPerPeriod);
      soundStep(nextStep, view, now + delay, secondsPerPeriod);
      nextStep++;
    }
  }
  return {follow, reset};
};
