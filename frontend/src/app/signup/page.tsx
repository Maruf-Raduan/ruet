import Link from "next/link";
import { AuthForm, AuthLayout, Field } from "@/components/auth-form";
import { Label } from "@/components/ui/label";

/** The backend checks the choice against its own list. */
const BANKS = ["BCB", "DOEL", "NEON", "OHB", "SKY"];

export default function SignUpPage() {
  return (
    <AuthLayout title="Register your bank">
      <AuthForm path="/auth/signup" button="Register bank">
        <div className="space-y-1.5">
          <Label htmlFor="bank">Bank</Label>
          <select
            id="bank"
            name="bank"
            required
            defaultValue=""
            className="h-11 w-full rounded-lg border border-input bg-card px-2.5 outline-ring focus-visible:outline-2"
          >
            <option value="" disabled>
              Choose your bank
            </option>
            {BANKS.map((bank) => (
              <option key={bank}>{bank}</option>
            ))}
          </select>
        </div>
        <Field label="Your name" name="name" autoComplete="name" maxLength={100} />
        <Field label="Work email" name="email" type="email" autoComplete="username" />
        <Field
          label="Password"
          name="password"
          type="password"
          autoComplete="new-password"
          minLength={10}
          hint="At least 10 characters."
        />
      </AuthForm>
      <p className="mt-6 text-muted-foreground">
        An admin approves your bank before you see any data.{" "}
        <Link href="/login" className="font-medium text-foreground underline underline-offset-4">
          Sign in instead
        </Link>
      </p>
    </AuthLayout>
  );
}
