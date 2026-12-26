/**
 * Whether a mouse event is the pointer moving, or the page moving under a pointer that rests.
 *
 * A list drawn, or drawn again, under a resting pointer is told "the pointer came in" by the browser: in the quick
 * switcher, the row it lay over took the choice from the best match, and Enter opened that note instead of the one whose
 * name was typed (26 December; the screen test had waited 30 seconds on it now and then since 5 November). The place on
 * the screen tells them apart. The first event after the list opens only says where the pointer is.
 */
export function pointerWatch(): { moved(event: { screenX: number; screenY: number }): boolean; forget(): void } {
  let last: { x: number; y: number } | null = null;
  return {
    moved({ screenX: x, screenY: y }) {
      const before = last;
      last = { x, y };
      return before !== null && (before.x !== x || before.y !== y);
    },
    forget() {
      last = null;
    },
  };
}
