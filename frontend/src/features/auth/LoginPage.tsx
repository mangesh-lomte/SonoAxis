import React, { useState } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { Lock, User, Eye, EyeOff, AlertCircle, ShieldCheck, CheckCircle2 } from 'lucide-react';
import { useAuth } from '../../contexts/AuthContext';
import { ClinicalBackground } from './ClinicalBackground';

export const LoginPage: React.FC = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const notice = (location.state as { notice?: string } | null)?.notice || null;
  const { login } = useAuth();
  const [username, setUsername] = useState<string>('mangesh');
  const [password, setPassword] = useState<string>('M@ngesh20021231');
  const [showPassword, setShowPassword] = useState<boolean>(false);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!username.trim() || !password) {
      setError('Enter your registered doctor username and password.');
      return;
    }

    try {
      setSubmitting(true);
      setError(null);
      await login(username.trim(), password);
      navigate('/', { replace: true });
    } catch (err: any) {
      setError(err.message || 'Authentication failed. Verify your credentials.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="relative min-h-dvh w-full bg-[#050b18] overflow-y-auto overflow-x-hidden flex flex-col items-center px-3 py-4 sm:p-4 font-sans"
      style={{
        paddingTop: 'max(1rem, env(safe-area-inset-top))',
        paddingBottom: 'max(1rem, env(safe-area-inset-bottom))',
        paddingLeft: 'max(0.75rem, env(safe-area-inset-left))',
        paddingRight: 'max(0.75rem, env(safe-area-inset-right))',
      }}
    >
      <ClinicalBackground />

      <div className="relative z-10 w-full max-w-md my-auto bg-white rounded-xl sm:rounded-2xl shadow-2xl border border-slate-200/90 overflow-hidden">
        {/* Brand Header */}
        <div className="bg-[#020617] px-4 py-4 sm:px-7 sm:py-6 border-b border-slate-800 flex items-center gap-3 sm:gap-3.5">
          <img
            src="/sonoaxis-logo.png"
            alt="SonoAxis logo"
            className="w-9 h-9 sm:w-11 sm:h-11 rounded-lg sm:rounded-xl object-contain shrink-0"
          />
          <div className="min-w-0 flex-1">
            <div className="text-lg sm:text-xl font-bold text-white tracking-tight leading-tight">
              Sono<span className="text-teal-400">Axis</span>
            </div>
            <p className="text-xs text-slate-400 mt-0.5 leading-snug break-words">
              Clinical Ultrasound &amp; Doppler Reporting Suite
            </p>
          </div>
        </div>

        {/* Form Body */}
        <form onSubmit={handleSubmit} className="p-4 sm:p-7 space-y-4 sm:space-y-5">
          <div>
            <h1 className="text-base sm:text-lg font-bold text-slate-900 tracking-tight">Clinician Sign In</h1>
            <p className="text-[13px] sm:text-xs text-slate-500 mt-1 leading-relaxed">
              Sign in with your Radiologist or Administrator account to access clinical reports and diagnostic workflows.
            </p>
          </div>

          {notice && (
            <div
              role="status"
              className="p-3 bg-emerald-50 border border-emerald-200 rounded-lg text-xs text-emerald-800 flex items-start sm:items-center gap-2 font-medium"
            >
              <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5 sm:mt-0" />
              <span className="min-w-0 break-words">{notice}</span>
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="p-3 bg-red-50 border border-red-200 rounded-lg text-xs text-red-700 flex items-start sm:items-center gap-2 font-medium"
            >
              <AlertCircle className="w-4 h-4 text-red-600 shrink-0 mt-0.5 sm:mt-0" />
              <span className="min-w-0 break-words">{error}</span>
            </div>
          )}

          <div className="space-y-3 sm:space-y-3.5">
            <div className="space-y-1.5">
              <label htmlFor="login-username" className="text-[11px] font-bold uppercase tracking-wider text-slate-600 block">
                Doctor Username
              </label>
              <div className="relative">
                <User className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  id="login-username"
                  type="text"
                  autoComplete="username"
                  required
                  value={username}
                  onChange={e => setUsername(e.target.value)}
                  placeholder="e.g. mangesh or sysadmin"
                  className="w-full h-11 sm:h-auto pl-9 pr-3 sm:py-2 bg-slate-50 border border-slate-200 rounded-lg text-base sm:text-sm text-slate-900 focus:bg-white focus:outline-none focus:border-teal-500"
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="login-password" className="text-[11px] font-bold uppercase tracking-wider text-slate-600 block">
                Password
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  id="login-password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={e => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  className="w-full h-11 sm:h-auto pl-9 pr-11 sm:py-2 bg-slate-50 border border-slate-200 rounded-lg text-base sm:text-sm text-slate-900 focus:bg-white focus:outline-none focus:border-teal-500"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(prev => !prev)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  className="absolute right-1.5 top-1/2 -translate-y-1/2 w-9 h-9 flex items-center justify-center text-slate-400 hover:text-slate-600 rounded-md cursor-pointer"
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full min-h-11 py-2.5 px-4 bg-teal-600 hover:bg-teal-700 disabled:opacity-50 text-white font-bold text-sm rounded-lg transition shadow-xs cursor-pointer"
          >
            {submitting ? 'Authenticating...' : 'Sign In to Workspace'}
          </button>

          <div className="pt-3 border-t border-slate-100 flex items-start sm:items-center gap-2 text-xs sm:text-[11px] leading-relaxed text-slate-500">
            <ShieldCheck className="w-4 h-4 text-teal-600 shrink-0 mt-0.5 sm:mt-0" />
            <span className="min-w-0">Authenticated local workstation · Role-based audit &amp; clinical sign-off</span>
          </div>
        </form>
      </div>
    </div>
  );
};
