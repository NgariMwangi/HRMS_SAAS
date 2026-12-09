import { forwardRef, useId, useState, type InputHTMLAttributes } from "react";
import { IconEye } from "./icons";
import "./password-input.css";

const PasswordInput = forwardRef<HTMLInputElement, Omit<InputHTMLAttributes<HTMLInputElement>, "type">>(
  function PasswordInput({ id, disabled, ...props }, ref) {
    const generatedId = useId();
    const inputId = id ?? generatedId;
    const [visible, setVisible] = useState(false);
    return (
      <span className="password-input">
        <input {...props} id={inputId} ref={ref} disabled={disabled} type={visible ? "text" : "password"} />
        <button className="password-input-toggle" type="button" disabled={disabled}
          aria-label={visible ? "Hide password" : "Show password"} aria-controls={inputId}
          aria-pressed={visible} title={visible ? "Hide password" : "Show password"}
          onClick={() => setVisible(value => !value)}>
          {visible ? <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m3 3 18 18M10.6 5.1 12 5c6.5 0 10 7 10 7a19 19 0 0 1-3 4M6.2 6.2C3.5 8.4 2 12 2 12s3.5 7 10 7c1.9 0 3.6-.6 5-1.5M10 10a3 3 0 0 0 4 4" /></svg> : <IconEye />}
        </button>
      </span>
    );
  },
);

export default PasswordInput;
