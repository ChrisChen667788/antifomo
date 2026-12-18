"use client";
import {
  type FormEvent,
  type ReactNode,
  useState,
  useSyncExternalStore,
} from "react";
import Image from "next/image";
import { CommercialIcon } from "./icons";
import { Notice } from "./ui";
// Server markup can appear before the login handlers are attached.
const subscribe = () => () => {};
const interactive = () => true;
const server = () => false;

export function TeamLogin({
  brand,
  user,
  setUser,
  password,
  setPassword,
  busy,
  error,
  onLogin,
}: {
  brand: ReactNode;
  user: string;
  setUser: (s: string) => void;
  password: string;
  setPassword: (s: string) => void;
  busy: boolean;
  error: string;
  onLogin: (event: FormEvent) => void;
}) {
  const ready = useSyncExternalStore(subscribe, interactive, server);
  const [visible, toggle] = useState(false);
  const [caps, warn] = useState(false);
  return (
    <main className="af-entry" id="commercial-content">
      <section className="af-mural">
        <Image
          src="/commercial-art/relay-20.webp"
          width={1254}
          height={1254}
          alt=""
          priority
          unoptimized
        />
        <div className="af-entry-title">
          <div className="cu-brand">{brand}</div>
          <h1>商业工作台</h1>
          <p>商机跟进、售前协作与项目交付</p>
        </div>
      </section>
      <section className="af-entry-form">
        <div className="af-fields">
          <h2>登录团队空间</h2>
          <p>使用空间管理员分配的账号。</p>
          <Notice error={error} />
          <form
            onSubmit={(e) => {
              toggle(false);
              onLogin(e);
            }}
          >
            <label htmlFor="team-account">账号</label>
            <input
              id="team-account"
              autoComplete="username"
              disabled={!ready}
              required
              placeholder="输入团队账号"
              value={user}
              onChange={(e) => setUser(e.target.value)}
            />
            <label htmlFor="team-secret">密码</label>
            <div className="af-secret">
              <input
                id="team-secret"
                type={visible ? "text" : "password"}
                autoComplete="current-password"
                disabled={!ready}
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="输入密码"
                onKeyUp={(e) => warn(!!e.getModifierState?.("CapsLock"))}
                onBlur={() => warn(false)}
              />
              <button
                type="button"
                disabled={!ready}
                aria-pressed={visible}
                aria-label={visible ? "隐藏密码" : "显示密码"}
                onClick={() => toggle(!visible)}
              >
                <svg
                  aria-hidden
                  width="20"
                  height="20"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.65"
                  strokeLinecap="round"
                >
                  <path d="M2 12Q6 5 12 5t10 7q-4 7-10 7T2 12Z" />
                  <circle cx="12" cy="12" r="3" />
                  {!visible && <path d="m4 4 16 16" />}
                </svg>
              </button>
            </div>
            {caps && <small role="status">已开启大写锁定</small>}
            <button
              className="cu-button af-submit"
              type="submit"
              disabled={busy || !ready}
            >
              {busy ? "正在登录…" : "登录"}
              <CommercialIcon name="arrow" size={17} />
            </button>
          </form>
          <p className="af-entry-note">
            登录仅在当前页面有效，刷新后需重新登录。
          </p>
          <a href="/commercial/preview/r5">
            查看交互预览
            <CommercialIcon name="arrow" size={16} />
          </a>
        </div>
      </section>
    </main>
  );
}
