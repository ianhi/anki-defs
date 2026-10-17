import { forwardRef, type InputHTMLAttributes } from 'react';

export interface CheckboxProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type'> {}

/**
 * Native checkbox with no added styling, so callers keep control of size via className
 * (e.g. `h-3 w-3`). Exists so checkboxes go through `ui/` like the other controls.
 */
const Checkbox = forwardRef<HTMLInputElement, CheckboxProps>((props, ref) => (
  <input type="checkbox" ref={ref} {...props} />
));
Checkbox.displayName = 'Checkbox';

export { Checkbox };
