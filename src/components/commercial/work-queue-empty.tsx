import Image from "next/image";
import type { TodayWork } from "@/lib/api/commercial-business";
import { CommercialIcon } from "./icons";
import styles from "./work-queue-empty.module.css";

export function isWorkQueueEmpty(today: TodayWork | null) {
  return Boolean(
    today &&
    !today.actionable.length &&
    !today.evidence_needed.length &&
    !today.exploration.length &&
    !today.closed.length &&
    !today.assignments?.length,
  );
}

export function WorkQueueEmpty({ onOpenRadar }: { onOpenRadar?: () => void }) {
  return (
    <div className={styles.empty} data-work-queue-empty="">
      <Image
        className={styles.art}
        src="/commercial-art/project-folder.webp"
        alt=""
        width={176}
        height={132}
        unoptimized
      />
      <div className={styles.copy}>
        <div role="status">
          <h3>当前还没有可见商机</h3>
          <p>从情报雷达查找客户或采购公告，核对原文后，再决定是否跟进。</p>
        </div>
        {onOpenRadar && (
          <button type="button" className="cu-button" onClick={onOpenRadar}>
            查看情报雷达 <CommercialIcon name="arrow" size={16} />
          </button>
        )}
      </div>
    </div>
  );
}
