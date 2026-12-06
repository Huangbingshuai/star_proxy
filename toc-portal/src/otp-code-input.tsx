import { OTPInput, REGEXP_ONLY_DIGITS } from "input-otp";

export function OtpCodeInput({
  value,
  onChange,
  invalid,
}: {
  value: string;
  onChange: (value: string) => void;
  invalid: boolean;
}) {
  return (
    <OTPInput
      value={value}
      onChange={onChange}
      maxLength={6}
      pattern={REGEXP_ONLY_DIGITS}
      inputMode="numeric"
      autoComplete="one-time-code"
      aria-label="邮箱验证码"
      aria-describedby="auth-code-help"
      aria-invalid={invalid || undefined}
      containerClassName="authOtpInput"
      pasteTransformer={(pasted) => pasted.replace(/[^0-9]/g, "")}
      render={({ slots }) => (
        <div className="authOtpSlots" aria-hidden="true">
          {slots.map((slot, index) => (
            <span
              className={`authOtpSlot${slot.isActive ? " active" : ""}`}
              key={index}
            >
              {slot.char ?? (slot.hasFakeCaret ? <i className="authOtpCaret" /> : null)}
            </span>
          ))}
        </div>
      )}
    />
  );
}
