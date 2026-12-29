import '../styles/mealBuddy.css'

export function MealBuddy() {
  return <svg className="meal-buddy" viewBox="0 0 96 96" width="76" height="76"
    aria-hidden="true" focusable="false">
    <ellipse cx="47" cy="86" rx="29" ry="4" fill="#308360" opacity=".18" stroke="none" />
    <g className="meal-buddy__pot">
      <path fill="#184d3c" d="M28 72q-9 13 4 13h6l2-11m24-2q9 13-4 13h-6l-2-11" />
      <path fill="#53d98b" d="M21 43C1 35 3 60 22 59M73 43c18-8 17 15-2 16" />
      <g className="meal-buddy__spoon">
        <path fill="#e5994e" d="m78 59 3-24c-11-7 0-25 7-20s7 18-1 21l-4 24q-4 5-5-1Z" />
        <path d="M85 20q-4 4-3 8" stroke="#ffe3a1" strokeWidth="3" />
      </g>
      <path fill="#57dc99" d="M17 40q0 37 22 38h14q22-1 22-38Z" />
      <path d="M22 44c1 20 9 27 21 28h10c11 0 16-6 19-12q-5 17-20 17H39Q20 76 18 44"
        fill="#22ad77" stroke="none" />
      <path d="M23 49q0 5 2 8" stroke="#ceffd6" strokeWidth="3" />
      <path fill="#fff1ca" d="M17 39c0-8 5-12 12-12 4-10 15-10 20-4 6-5 15-1 17 5q8 0 9 11Z" />
      <g fill="#d89649" stroke="none">
        <ellipse cx="29" cy="32" rx="3" ry="1.6" />
        <circle cx="38" cy="27" r="1.8" />
        <ellipse cx="56" cy="31" rx="3" ry="1.7" />
        <circle cx="65" cy="32" r="1.6" />
      </g>
      <path fill="#8ce273" d="M46 25Q30 24 31 12q13-1 15 13Z" />
      <path fill="#3ccb81" d="M46 25Q42 7 60 6q2 15-14 19Z" />
      <rect x="14" y="37" width="64" height="8" rx="4" fill="#b4f8b8" />
      <g className="meal-buddy__eyes" fill="#173d34" stroke="none">
        <ellipse cx="35" cy="55" rx="2.8" ry="3.6" />
        <ellipse cx="57" cy="55" rx="2.8" ry="3.6" />
      </g>
      <path d="M41 60c2 6 8 6 10 0" />
      <path d="M29 62h4m26 0h4" stroke="#ff9481" strokeWidth="4" />
      <path fill="#80e4a1" d="M74 55q6-7 11-2t-4 10q-7 1-9-3" />
    </g>
    <path d="m13 13 2 6 6 2-6 2-2 6-2-6-6-2 6-2ZM72 7v7m-3.5-3.5h7"
      fill="#ffce5d" stroke="#efaa31" strokeWidth="2" />
  </svg>
}
