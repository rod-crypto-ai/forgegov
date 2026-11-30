"use client";

import Link from "next/link";
import { FormEvent, Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Building2, CheckCircle2, LockKeyhole, MailCheck, ShieldCheck } from "lucide-react";
import { authFetch } from "@/lib/api";
import { useAuth } from "@/components/auth-provider";
import { ForgeGovAuthBrand } from "@/components/forgegov-logo";

type RegistrationConfig={
  mode:string;
  public_registration:boolean;
  business_email_required:boolean;
  terms_version:string;
  privacy_version:string;
  password_min_length:number;
};
type RegisterResult={
  email?:string;
  email_verified:boolean;
  verification_email_sent?:boolean;
  next_step:string;
  pending_organization?:{id:number;name:string}|null;
};

function RegisterForm() {
  const router=useRouter();
  const params=useSearchParams();
  const {reload}=useAuth();
  const invite=params.get("invite")||"";
  const [config,setConfig]=useState<RegistrationConfig|null>(null);
  const [configFailed,setConfigFailed]=useState(false);
  const [configAttempt,setConfigAttempt]=useState(0);
  const [form,setForm]=useState({first_name:"",last_name:"",email:"",password:"",organization_name:"",accept_terms:false,accept_privacy:false});
  const [message,setMessage]=useState("");
  const [loading,setLoading]=useState(false);

  useEffect(()=>{
    let active=true;
    authFetch<RegistrationConfig>("/auth/registration-config/")
      .then(row=>{if(active)setConfig(row)})
      .catch(()=>{if(active)setConfigFailed(true)});
    return()=>{active=false};
  },[configAttempt]);
  function set(name:string,value:string|boolean){setForm(current=>({...current,[name]:value}));}

  async function submit(e:FormEvent){
    e.preventDefault();
    setLoading(true);
    setMessage("");
    try{
      const result=await authFetch<RegisterResult>("/auth/register/",{
        method:"POST",
        body:JSON.stringify({...form,invitation_token:invite}),
      });
      if(result.email_verified&&result.next_step==="workspace"){
        await reload();
        router.replace("/");
        return;
      }
      if(result.email_verified&&result.next_step==="sign_in_for_mfa"){
        router.replace("/sign-in?security=enroll");
        return;
      }
      router.replace(`/verify-email?email=${encodeURIComponent(result.email||form.email)}`);
    }catch(error){
      setMessage(error instanceof Error?error.message:"Registration failed");
    }finally{
      setLoading(false);
    }
  }

  if(!config){
    return <main className="auth-page"><section className="auth-card">
      <ForgeGovAuthBrand subtitle="Account registration"/>
      {configFailed ? <>
        <h1>Registration is temporarily unavailable</h1>
        <p role="alert">ForgeGov could not check how your account can be created.</p>
        <button className="primary-button" type="button" onClick={()=>{setConfigFailed(false);setConfigAttempt(count=>count+1)}}>Try again</button>
        <p className="auth-switch"><Link href="/support">Contact support</Link> or <Link href="/sign-in">sign in</Link>.</p>
      </> : <p role="status">Checking registration availability…</p>}
    </section></main>;
  }

  const controlled=!config.public_registration&&!invite;
  if(controlled){
    return <main className="auth-page"><section className="auth-card">
      <ForgeGovAuthBrand subtitle="Controlled access"/>
      <ShieldCheck size={36}/>
      <h1>ForgeGov access is controlled</h1>
      <p>Ask your company owner for an invitation or request access for your company.</p>
      <div className="identity-feature-list">
        <span><MailCheck size={16}/> Verified email identity</span>
        <span><Building2 size={16}/> Company-controlled membership</span>
        <span><LockKeyhole size={16}/> Role-based workspace access</span>
      </div>
      <Link className="primary-button auth-link-button" href="/sign-in">Sign in</Link>
      <p className="auth-switch">Need company access? <Link href="/request-access">Submit an access request</Link>, or ask your company owner for an invitation.</p>
    </section></main>
  }

  return <main className="auth-page"><section className="auth-card auth-card-wide">
    <ForgeGovAuthBrand subtitle="Secure GovCon workspace"/>
    <div className="identity-heading"><ShieldCheck size={34}/><div><h1>{invite?"Join your ForgeGov company":"Create your ForgeGov account"}</h1><p>{invite?"Your invitation binds this account to the company that invited you.":"Verify your work email, then set up your company workspace or request to join an existing one. A new workspace may require a subscription before you can use it."}</p></div></div>
    <form onSubmit={submit} className="auth-grid">
      <label><span>First name</span><input value={form.first_name} onChange={e=>set("first_name",e.target.value)} required autoComplete="given-name"/></label>
      <label><span>Last name</span><input value={form.last_name} onChange={e=>set("last_name",e.target.value)} required autoComplete="family-name"/></label>
      <label className="full"><span>{config?.business_email_required&&!invite?"Business email":"Work email"}</span><input type="email" value={form.email} onChange={e=>set("email",e.target.value)} required autoComplete="email"/><small>{invite?"Use the same email address that received the invitation.":"Your email is verified before workspace access is activated."}</small></label>
      {!invite&&<label className="full"><span>Company name</span><input value={form.organization_name} onChange={e=>set("organization_name",e.target.value)} required placeholder="Howard Dynamics" autoComplete="organization"/><small>If your verified email domain already belongs to a ForgeGov company, you will request access instead of creating a duplicate company.</small></label>}
      <label className="full"><span>Password</span><input type="password" value={form.password} onChange={e=>set("password",e.target.value)} required minLength={config?.password_min_length||15} autoComplete="new-password"/><small>Use at least {config?.password_min_length||15} characters. ForgeGov does not require arbitrary symbol or capitalization patterns.</small></label>
      <div className="full auth-consent-box">
        <label><input type="checkbox" checked={form.accept_terms} onChange={e=>set("accept_terms",e.target.checked)} required/><span>I agree to the <Link href="/terms" target="_blank">ForgeGov Terms of Use</Link>.</span></label>
        <label><input type="checkbox" checked={form.accept_privacy} onChange={e=>set("accept_privacy",e.target.checked)} required/><span>I acknowledge the <Link href="/privacy" target="_blank">ForgeGov Privacy Notice</Link>.</span></label>
      </div>
      {message&&<p className="form-error full">{message}</p>}
      <button className="primary-button full" disabled={loading}>{loading?"Securing account…":invite?"Accept invitation & create account":"Create secure account"}</button>
    </form>
    <div className="identity-trust-row"><span><CheckCircle2 size={15}/> Email verification</span><span><CheckCircle2 size={15}/> Expiring invitations</span><span><CheckCircle2 size={15}/> Security audit trail</span></div>
    <p className="auth-switch">Already registered? <Link href="/sign-in">Sign in</Link></p>
  </section></main>;
}

export default function RegisterPage() {
  return <Suspense fallback={<main className="auth-page"><section className="auth-card"><p>Loading secure registration…</p></section></main>}><RegisterForm/></Suspense>;
}
