// src/utils/f1Colors.js
export const COMPOUND_COLORS = {
  SOFT:         '#E8002D',
  MEDIUM:       '#FFF200',
  HARD:         '#F0F0F0',
  INTERMEDIATE: '#39B54A',
  INTER:        '#39B54A',
  WET:          '#0067FF',
  UNKNOWN:      '#555555',
};

export const COMPOUND_LABELS = {
  SOFT: 'S', MEDIUM: 'M', HARD: 'H',
  INTERMEDIATE: 'I', INTER: 'I', WET: 'W', UNKNOWN: '?',
};

export const TEAM_COLORS = {
  'Red Bull Racing': '#3671C6',
  'Red Bull':        '#3671C6',
  'Ferrari':         '#E8002D',
  'Mercedes':        '#27F4D2',
  'McLaren':         '#FF8000',
  'Aston Martin':    '#229971',
  'Alpine':          '#FF87BC',
  'Williams':        '#64C4FF',
  'Racing Bulls':    '#6692FF',
  'RB':              '#6692FF',
  'Kick Sauber':     '#52E252',
  'Sauber':          '#52E252',
  'Haas':            '#B6BABD',
  'Haas F1 Team':    '#B6BABD',
  'Audi':            '#BB0A30',
  'Cadillac':        '#C0A062',
  'AlphaTauri':      '#5E8FAA',
  'Alfa Romeo':      '#C92D4B',
  'Racing Point':    '#F596C8',
  'Renault':         '#FFF500',
  'Toro Rosso':      '#469BFF',
  'Force India':     '#F596C8',
};

export function getTeamColor(teamName) {
  // Some sources add a suffix: "RB F1 Team", "Alpine F1 Team"
  return TEAM_COLORS[teamName] || TEAM_COLORS[teamName?.replace(/ F1 Team$/, '')] || '#555555';
}

export function getCompoundColor(compound) {
  return COMPOUND_COLORS[compound?.toUpperCase()] || COMPOUND_COLORS.UNKNOWN;
}

export function getCompoundLabel(compound) {
  return COMPOUND_LABELS[compound?.toUpperCase()] || '?';
}
