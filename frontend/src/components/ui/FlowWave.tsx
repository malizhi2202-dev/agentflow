import { memo, useId } from 'react';

const strands = Array.from({ length: 42 }, (_, i) => {
  const t = i / 41;
  return `M-10 ${30 + 270*t} C230 ${400 - 340*t} 330 ${-120 + 540*t} 570 ${150 + 92*t} S840 ${20 + 300*t} 1030 ${230 - 240*t}`;
});

export default memo(function FlowWave() {
  const id = useId();
  return (
    <svg aria-hidden="true" className="flow-wave" viewBox="0 0 1000 300" preserveAspectRatio="none">
      <defs>
        <linearGradient id={id} gradientUnits="userSpaceOnUse" x2="1000">
          <stop stopColor="#3ca7ff" />
          <stop offset=".32" stopColor="#59ffe0" />
          <stop offset=".68" stopColor="#3cadff" />
          <stop offset="1" stopColor="#306eff" stopOpacity="0" />
        </linearGradient>
      </defs>
      <g fill="none" stroke={`url(#${id})`} strokeLinecap="round" strokeDasharray=".2 7" strokeWidth="1.7">
        {strands.map((d, index) => <path key={index} d={d} strokeDashoffset={index * .27} />)}
      </g>
    </svg>
  );
});
