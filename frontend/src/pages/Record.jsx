import { useState, useEffect, useRef } from 'react';
import { LogOut, User, Footprints, CheckCircle, PlayCircle, AlertCircle } from 'lucide-react';

// Each step saves a labeled capture of the raw UDP packets to
// backend/data/captures/. scripts/eval.py replays those files to measure
// how well presence detection works in your room.
const STEPS = [
  {
    id: 'empty',
    label: 'Empty Room',
    icon: LogOut,
    color: '#00f2fe',
    duration: 60,
    instruction: 'Leave the room and stay out for the full 60 seconds.',
    tip: 'Close the door if you can. Pets count as people here.',
  },
  {
    id: 'still',
    label: 'Sitting Still',
    icon: User,
    color: '#9b51e0',
    duration: 60,
    instruction: 'Sit still somewhere in the room for 60 seconds.',
    tip: 'This is the hardest case to detect, so it matters most.',
  },
  {
    id: 'walking',
    label: 'Walking Around',
    icon: Footprints,
    color: '#e0a020',
    duration: 60,
    instruction: 'Walk around the room normally for 60 seconds.',
    tip: 'Cover the whole room. Walk past all three boards.',
  },
];

function CountdownRing({ seconds, total, color }) {
  const r = 36;
  const circ = 2 * Math.PI * r;
  const dash = circ * (1 - seconds / total);

  return (
    <svg width={90} height={90} style={{ transform: 'rotate(-90deg)' }}>
      <circle cx={45} cy={45} r={r} fill="none" stroke="#1a2030" strokeWidth={6} />
      <circle
        cx={45} cy={45} r={r} fill="none"
        stroke={color} strokeWidth={6}
        strokeDasharray={circ}
        strokeDashoffset={dash}
        strokeLinecap="round"
        style={{ transition: 'stroke-dashoffset 1s linear' }}
      />
      <text x={45} y={45} textAnchor="middle" dominantBaseline="central"
        fill="#fff" fontSize={18} fontWeight="bold"
        style={{ transform: 'rotate(90deg)', transformOrigin: '45px 45px' }}>
        {seconds}
      </text>
    </svg>
  );
}

export default function Record() {
  const [activeStep, setActiveStep] = useState(null);
  const [countdown, setCountdown] = useState(0);
  const [saved, setSaved] = useState({}); // step id -> { file, packets }
  const [stepError, setStepError] = useState(null);
  const timerRef = useRef(null);

  async function stopRecording(stepId) {
    try {
      const res = await fetch('/api/v1/recording/stop', { method: 'POST' });
      const data = await res.json();
      if (stepId) setSaved(prev => ({ ...prev, [stepId]: data }));
    } catch (e) {
      setStepError(`Could not stop recording: ${e.message}`);
    }
  }

  async function startStep(step) {
    setStepError(null);
    try {
      const res = await fetch('/api/v1/recording/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: step.id }),
      });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || `Server returned ${res.status}`);
    } catch (e) {
      setStepError(`Could not start recording: ${e.message}`);
      return;
    }

    setActiveStep(step.id);
    setCountdown(step.duration);
    let remaining = step.duration;
    timerRef.current = setInterval(() => {
      remaining -= 1;
      setCountdown(remaining);
      if (remaining <= 0) {
        clearInterval(timerRef.current);
        stopRecording(step.id);
        setActiveStep(null);
      }
    }, 1000);
  }

  function cancelStep() {
    clearInterval(timerRef.current);
    stopRecording(null);
    setActiveStep(null);
  }

  useEffect(() => () => clearInterval(timerRef.current), []);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      <div>
        <h1 style={{ fontSize: '1.875rem', fontWeight: 'bold' }}>Record Sessions</h1>
        <p style={{ color: 'var(--text-secondary)', marginTop: '0.5rem', maxWidth: 560 }}>
          Record labeled sessions in your own room. Each one is saved to
          backend/data/captures/. Run <code>python scripts/eval.py backend/data/captures</code> to
          see how often presence detection got each one right. Nothing is trained; the detector
          doesn't change based on these.
        </p>
      </div>

      {STEPS.map((step, idx) => {
        const isActive = activeStep === step.id;
        const result = saved[step.id];
        const isLocked = activeStep && !isActive;
        const Icon = step.icon;

        return (
          <div
            key={step.id}
            className="card"
            style={{
              borderColor: result ? `${step.color}66` : isActive ? step.color : undefined,
              opacity: isLocked ? 0.5 : 1,
              transition: 'border-color 0.3s, opacity 0.3s',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'flex-start', gap: '1rem' }}>
              <div style={{
                width: 44, height: 44, borderRadius: '50%', flexShrink: 0,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                background: result ? `${step.color}22` : 'rgba(255,255,255,0.05)',
                border: `2px solid ${result ? step.color : '#333'}`,
              }}>
                {result
                  ? <CheckCircle size={22} color={step.color} />
                  : <Icon size={20} color={isActive ? step.color : '#888'} />}
              </div>

              <div style={{ flex: 1 }}>
                <span style={{ fontWeight: 'bold', fontSize: '1rem' }}>
                  Step {idx + 1}: {step.label}
                </span>
                <p style={{ color: 'var(--text-secondary)', fontSize: '0.875rem', margin: '0.3rem 0' }}>
                  {step.instruction}
                </p>
                <p style={{ color: '#666', fontSize: '0.8rem' }}>{step.tip}</p>

                {result && !isActive && (
                  <p style={{ color: step.color, fontSize: '0.8rem', marginTop: '0.4rem' }}>
                    Saved {result.packets} packets to {result.file}
                  </p>
                )}

                {isActive && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: '1.5rem', marginTop: '1rem' }}>
                    <CountdownRing seconds={countdown} total={step.duration} color={step.color} />
                    <div>
                      <div style={{ color: step.color, fontWeight: 'bold' }}>Recording…</div>
                      <div style={{ color: 'var(--text-secondary)', fontSize: '0.8rem', marginTop: 4 }}>
                        {countdown}s remaining
                      </div>
                      <button
                        onClick={cancelStep}
                        style={{ marginTop: 8, padding: '4px 12px', background: 'rgba(255,80,80,0.15)',
                          border: '1px solid #ff5050', borderRadius: 6, color: '#ff8080',
                          cursor: 'pointer', fontSize: '0.8rem' }}>
                        Cancel
                      </button>
                    </div>
                  </div>
                )}

                {!isActive && !isLocked && (
                  <button
                    onClick={() => startStep(step)}
                    style={{
                      marginTop: '0.75rem',
                      padding: '8px 20px',
                      background: result ? 'rgba(255,255,255,0.05)' : `${step.color}22`,
                      border: `1px solid ${result ? '#444' : step.color}`,
                      borderRadius: 8, color: result ? '#888' : step.color,
                      cursor: 'pointer', fontWeight: 'bold', fontSize: '0.875rem',
                      display: 'flex', alignItems: 'center', gap: '0.5rem',
                    }}>
                    <PlayCircle size={16} />
                    {result ? 'Record again' : 'Start Recording'}
                  </button>
                )}
              </div>
            </div>
          </div>
        );
      })}

      {stepError && (
        <div style={{ color: '#ff8080', display: 'flex', alignItems: 'center', gap: '0.5rem', fontSize: '0.875rem' }}>
          <AlertCircle size={16} /> {stepError}
        </div>
      )}
    </div>
  );
}
