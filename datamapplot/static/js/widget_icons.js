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
    text: icon('<path d="M3.5 5V3.5h9V5M8 3.5v9M6 12.5h4" stroke-width="1.3"/>'),
    arrow: icon('<path d="M3 13L13 3M7 3h6v6" stroke-width="1.3" stroke-linejoin="round"/>'),
    circle: icon('<circle cx="8" cy="8" r="5.5" stroke-width="1.3"/>'),
    rectangle: icon('<rect x="2.5" y="3.5" width="11" height="9" rx="0.5" stroke-width="1.3"/>'),
    undo: icon('<path d="M5.5 2.5L2.5 5.5l3 3M2.5 5.5h7a4 4 0 0 1 0 8H6" stroke-width="1.3" stroke-linejoin="round"/>'),
    redo: icon('<path d="M10.5 2.5l3 3-3 3M13.5 5.5h-7a4 4 0 0 0 0 8H10" stroke-width="1.3" stroke-linejoin="round"/>'),
    download: icon('<path d="M8 2.5v7.5M5 7l3 3 3-3M2.5 13.5h11" stroke-width="1.3" stroke-linejoin="round"/>'),
    upload: icon('<path d="M8 10V2.5M5 5.5l3-3 3 3M2.5 13.5h11" stroke-width="1.3" stroke-linejoin="round"/>'),
    play: icon('<path d="M5 3.5v9l7.5-4.5z" fill="currentColor" stroke-linejoin="round"/>'),
    pause: icon('<path d="M5.5 3.5v9M10.5 3.5v9" stroke-width="2"/>'),
    link: icon('<path d="M6.5 9.5l3-3M7.5 4.5l1.3-1.3a2.8 2.8 0 0 1 4 4L11.5 8.5M8.5 11.5l-1.3 1.3a2.8 2.8 0 0 1-4-4L4.5 7.5" stroke-width="1.3" stroke-linejoin="round"/>'),
    // What becomes of the selection (left) with the next one (right)
    replace: icon(left + filled(right)),
    add: icon(filled(left) + filled(right)),
    subtract: icon(filled('<path d="M8 4A4.5 4.5 0 1 0 8 12A4.5 4.5 0 0 1 8 4"/>') + right),
    intersect: icon(left + right + filled('<path d="M8 4A4.5 4.5 0 0 1 8 12A4.5 4.5 0 0 1 8 4"/>')),
  };
})();
