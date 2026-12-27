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
  lang = "zh",
  switchLanguage,
  brand,
  user,
  setUser,
  password,
  setPassword,
  busy,
  error,
  onLogin,
}: {
  lang?: "zh" | "en";
  switchLanguage?: () => void;
  brand: ReactNode;
  user: string;
  setUser: (s: string) => void;
  password: string;
  setPassword: (s: string) => void;
  busy: boolean;
  error: string;
  onLogin: (event: FormEvent) => void;
}) {
  const en = lang === "en";
  const ready = useSyncExternalStore(subscribe, interactive, server);
  const [visible, toggle] = useState(false);
  const [caps, warn] = useState(false);
  return (
    <main lang={lang} className="af-entry" id="commercial-content">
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
          <h1>{en ? "Commercial workspace" : "商业工作台"}</h1>
          <p>
            {en
              ? "Sales, presales and delivery in one project record"
              : "商机跟进、售前协作与项目交付"}
          </p>
        </div>
      </section>
      <section className="af-entry-form">
        <div className="af-fields">
          {switchLanguage && (
            <button
              className="r21-language"
              lang={en ? "zh-Hans" : "en"}
              type="button"
              disabled={!ready || busy}
              onClick={switchLanguage}
            >
              {en ? "简体中文" : "English"}
            </button>
          )}
          <h2>{en ? "Sign in to your team" : "登录团队空间"}</h2>
          <p>
            {en
              ? "Use the account provided by your workspace administrator."
              : "使用空间管理员分配的账号。"}
          </p>
          <Notice
            error={
              en && error
                ? "Sign-in unavailable. Check your credentials or session and try again."
                : error
            }
          />
          <form
            aria-busy={busy}
            onSubmit={(e) => {
              toggle(false);
              onLogin(e);
            }}
          >
            <label htmlFor="team-account">{en ? "Username" : "账号"}</label>
            <input
              id="team-account"
              autoComplete="username"
              disabled={busy || !ready}
              required
              placeholder={en ? "Team account" : "输入团队账号"}
              value={user}
              onChange={(e) => setUser(e.target.value)}
            />
            <label htmlFor="team-secret">{en ? "Password" : "密码"}</label>
            <div className="af-secret">
              <input
                id="team-secret"
                type={visible ? "text" : "password"}
                autoComplete="current-password"
                disabled={busy || !ready}
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={en ? "Password" : "输入密码"}
                onKeyDown={(e) => warn(!!e.getModifierState?.("CapsLock"))}
                onKeyUp={(e) => warn(!!e.getModifierState?.("CapsLock"))}
                onBlur={() => warn(false)}
              />
              <button
                type="button"
                disabled={busy || !ready}
                aria-pressed={visible}
                aria-label={
                  en
                    ? visible
                      ? "Hide password"
                      : "Show password"
                    : visible
                      ? "隐藏密码"
                      : "显示密码"
                }
                onClick={() => toggle(!visible)}
              >
                <CommercialIcon name={visible ? "eye" : "concealed"} size={20} />
              </button>
            </div>
            {caps && (
              <small role="status">
                {en ? "Caps Lock is on" : "已开启大写锁定"}
              </small>
            )}
            <button
              className="cu-button af-submit"
              type="submit"
              disabled={busy || !ready}
            >
              {en
                ? busy
                  ? "Signing in…"
                  : "Sign in"
                : busy
                  ? "正在登录…"
                  : "登录"}
              <CommercialIcon name="arrow" size={17} />
            </button>
          </form>
          <p className="af-entry-note">
            <CommercialIcon name="clock" size={15} />
            {en
              ? "Refreshing the page signs you out."
              : "登录仅在当前页面有效，刷新后需重新登录。"}
          </p>
          {!en && (
            <a href="/commercial/preview/r5">
              查看交互预览
              <CommercialIcon name="arrow" size={16} />
            </a>
          )}
        </div>
      </section>
    </main>
  );
}
