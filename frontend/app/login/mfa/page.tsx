import QRCode from "qrcode";
import { redirect } from "next/navigation";
import { CodeForm } from "@/components/CodeForm";
import { beginEnrollment, fetchCurrentUser } from "@/lib/auth-api";

export default async function SecondFactorPage() {
  const user = await fetchCurrentUser();
  if (!user) redirect("/login");
  if (user.mfa_verified) redirect(user.must_change_password ? "/login/password" : "/");

  if (user.totp_enabled) {
    return (
      <div className="mx-auto max-w-sm space-y-6">
        <h1 className="text-2xl font-semibold">Two-factor code</h1>
        <p className="text-sm text-muted-foreground">Enter the 6-digit code from your authenticator app.</p>
        <CodeForm />
      </div>
    );
  }

  const enrollment = await beginEnrollment();
  const qrCode = await QRCode.toDataURL(enrollment.provisioning_uri, { margin: 1, width: 220 });

  return (
    <div className="mx-auto max-w-sm space-y-6">
      <h1 className="text-2xl font-semibold">Set up two-factor authentication</h1>
      <p className="text-sm text-muted-foreground">
        Scan this code with an authenticator app (for example Microsoft Authenticator or Google Authenticator), then
        enter the 6-digit code it shows.
      </p>
      {/* eslint-disable-next-line @next/next/no-img-element -- a data: URL, nothing for next/image to optimize */}
      <img src={qrCode} alt="QR code for your authenticator app" width={220} height={220} />
      <p className="text-sm text-muted-foreground">
        Can&apos;t scan? Enter this key instead: <code className="break-all font-mono">{enrollment.secret}</code>
      </p>
      <CodeForm />
    </div>
  );
}
