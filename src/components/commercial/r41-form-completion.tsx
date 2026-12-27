import { CommercialIcon } from "./icons";
import styles from "./project-form.module.css";

// The meter describes field completion only. A full meter does not authorise
// a write or invalidate a correction that came back from another department.
export function FormCompletion({
  en = false,
  total,
  filled,
  disabled,
  target,
}: {
  en?: boolean;
  total: number;
  filled: number;
  disabled: boolean;
  target?: {
    id: string;
    correction: boolean;
    label: string;
    jump: () => void;
  };
}) {
  const locate = target?.correction
    ? en ? "Review field" : "定位待修改项"
    : en ? "Next required field" : "定位待填项";
  return (
    <div className={styles.completion} data-form-completion="">
      <div className={styles.count}>
        <span>{en ? "Required" : "必填项"} {filled} / {total}</span>
        <progress
          aria-label={en ? "Required fields filled" : "已填写必填项"}
          aria-valuetext={en ? `${filled} of ${total} filled` : `已填写 ${filled} 项，共 ${total} 项`}
          value={filled}
          max={total}
        />
      </div>
      {target ? (
        <button
          type="button"
          aria-controls={target.id}
          disabled={disabled}
          onClick={target.jump}
        >
          <CommercialIcon name="focus" size={16} />
          <span>{locate} · {target.label}</span>
        </button>
      ) : (
        <span className={styles.filled} role="status">
          <CommercialIcon name="check" size={16} />
          {en ? "Required fields filled" : "必填项已填齐"}
        </span>
      )}
    </div>
  );
}
