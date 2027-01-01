import Link from "next/link";
import { AuthForm, AuthLayout, DemoLogin, Field } from "@/components/auth-form";

export default function LoginPage() {
  return (
    <AuthLayout title="Sign in">
      <AuthForm path="/auth/login" button="Sign in">
        <Field label="Email" name="email" type="email" autoComplete="username" autoFocus />
        <Field label="Password" name="password" type="password" autoComplete="current-password" />
      </AuthForm>
      <DemoLogin />
      <p className="mt-6 text-muted-foreground">
        Is your bank new here?{" "}
        <Link href="/signup" className="font-medium text-foreground underline underline-offset-4">
          Register your bank
        </Link>
      </p>
    </AuthLayout>
  );
}
