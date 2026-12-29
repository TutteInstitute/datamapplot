/** Icons for buttons, in the colour of the text. */
const widgetIcons = (() => {
  const icon = (content) => (
    `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-linecap="round" aria-hidden="true">${content}</svg>`
  );
  const left = '<circle cx="6" cy="8" r="4.5"/>';
  const right = '<circle cx="10" cy="8" r="4.5"/>';
  const filled = (shape) => shape.replace('/>', ' fill="currentColor"/>');
  return {
    close: icon('<path d="M4 4l8 8M12 4l-8 8" stroke-width="1.5"/>'),
    // What becomes of the selection (left) with the next one (right)
    replace: icon(left + filled(right)),
    add: icon(filled(left) + filled(right)),
    subtract: icon(filled('<path d="M8 4A4.5 4.5 0 1 0 8 12A4.5 4.5 0 0 1 8 4"/>') + right),
    intersect: icon(left + right + filled('<path d="M8 4A4.5 4.5 0 0 1 8 12A4.5 4.5 0 0 1 8 4"/>')),
  };
})();
