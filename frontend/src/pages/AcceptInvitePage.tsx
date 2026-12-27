import { useEffect, useState, type FormEvent } from "react";
import { studioFlowClient, type TenantMemberDTO } from "../api/client";

// Capture and strip URL hash token once outside React StrictMode double-effects so the
// one-time secret never stays in browser history/Referer while surviving dev double-mounts.
let capturedInviteToken: string | null = null;
function consumeInviteTokenFromLocation(): string | null {
  if (capturedInviteToken !== null) {
    return capturedInviteToken;
  }
  const hash = window.location.hash || "";
  const match = /token=([^&]+)/.exec(hash);
  if (hash) {
    window.history.replaceState(null, "", window.location.pathname);
  }
  if (match) {
    const raw = decodeURIComponent(match[1]).trim();
    if (raw) {
      capturedInviteToken = raw;
      return raw;
    }
  }
  return null;
}

export function AcceptInvitePage() {
  const [inviteToken, setInviteToken] = useState<string | null>(null);
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [acceptedMember, setAcceptedMember] = useState<TenantMemberDTO | null>(null);

  useEffect(() => {
    const token = consumeInviteTokenFromLocation();
    if (!token || token.length < 16) {
      setError(
        "Liên kết mời không hợp lệ hoặc đã bị thiếu mã xác thực. Vui lòng yêu cầu Chủ studio tạo liên kết mời mới.",
      );
      return;
    }
    setInviteToken(token);
  }, []);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!inviteToken) return;
    setError(null);

    if (password.length < 12) {
      setError("Mật khẩu phải có ít nhất 12 ký tự.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Mật khẩu xác nhận không khớp.");
      return;
    }

    setSubmitting(true);
    try {
      const member = await studioFlowClient.acceptStaffInvite({
        inviteToken,
        password,
        fullName: fullName.trim() || undefined,
      });
      // Wipe token from module and component memory once accepted
      capturedInviteToken = null;
      setInviteToken(null);
      setPassword("");
      setConfirmPassword("");
      setAcceptedMember(member);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Không thể chấp nhận lời mời. Mã mời có thể đã hết hạn, đã sử dụng hoặc bị thu hồi.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="sf-shell" data-testid="accept-invite-page">
      <header className="sf-header">
        <div className="sf-brand">
          <span className="sf-brand-mark">SF</span>
          <div>
            <h1>StudioFlow</h1>
            <p className="sf-subtitle">Kích hoạt tài khoản nhân sự Studio</p>
          </div>
        </div>
      </header>

      <main className="sf-main">
        {acceptedMember ? (
          <section className="sf-card sf-login" data-testid="accept-invite-success">
            <h2>Kích hoạt thành công</h2>
            <p>
              Tài khoản <strong>{acceptedMember.email}</strong> đã được kích hoạt với vai trò{" "}
              <span className="sf-badge">{acceptedMember.role}</span>.
            </p>
            <button
              type="button"
              data-testid="accept-invite-goto-login"
              onClick={() => {
                window.location.assign("/");
              }}
            >
              Đi đến trang Đăng nhập
            </button>
          </section>
        ) : (
          <form
            className="sf-card sf-login"
            onSubmit={(e) => void handleSubmit(e)}
            data-testid="accept-invite-form"
          >
            <h2>Chấp nhận lời mời tham gia Studio</h2>
            <p className="sf-muted">
              Liên kết này chỉ dùng một lần. Nếu bạn đã có tài khoản StudioFlow bằng email được mời,
              hệ thống sẽ liên kết tài khoản hiện có của bạn một cách an toàn.
            </p>
            {error && (
              <div className="sf-alert" role="alert" data-testid="accept-invite-error">
                {error}
              </div>
            )}
            <label>
              Họ và tên (tùy chọn cập nhật)
              <input
                type="text"
                data-testid="accept-invite-fullname"
                placeholder="Nguyễn Văn A"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                disabled={!inviteToken || submitting}
              />
            </label>
            <label>
              Mật khẩu (tối thiểu 12 ký tự)
              <input
                type="password"
                data-testid="accept-invite-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                minLength={12}
                required
                disabled={!inviteToken || submitting}
              />
            </label>
            <label>
              Xác nhận mật khẩu
              <input
                type="password"
                data-testid="accept-invite-confirm-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                minLength={12}
                required
                disabled={!inviteToken || submitting}
              />
            </label>
            <button
              type="submit"
              data-testid="accept-invite-submit"
              disabled={!inviteToken || submitting}
            >
              {submitting ? "Đang kích hoạt..." : "Chấp nhận lời mời"}
            </button>
          </form>
        )}
      </main>
    </div>
  );
}
