// src/utils/motionPrefs.js
export const reducedMotion =
  typeof window !== 'undefined'
    ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
    : false;

/**
 * Returns motion-safe variants for Framer Motion.
 * Usage: <motion.div variants={motionVariants(initial, animate)} />
 */
export function motionVariants(initial, animate, exit = {}) {
  if (reducedMotion) {
    return {
      initial: {},
      animate: {},
      exit: {},
    };
  }
  return { initial, animate, exit };
}
