import Link from 'next/link'
import { Button } from '@/components/ui/button'
import { isFeatureEnabled } from '@/lib/features'

export default function Home() {
  const showLegalLinks = isFeatureEnabled('legalPages')

  return (
    <main className="flex min-h-screen flex-col items-center justify-between p-24 bg-gradient-to-br from-slate-900 via-slate-800 to-slate-900">
      <div className="z-10 w-full max-w-5xl items-center justify-between font-mono">
        <div className="flex flex-col items-center gap-8 text-center">
          {/* Logo/Brand */}
          <div className="flex items-center gap-3">
            <div className="bg-gradient-to-r from-blue-500 to-cyan-500 p-2 rounded-lg">
              <svg
                className="w-8 h-8 text-white"
                fill="currentColor"
                viewBox="0 0 24 24"
              >
                <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-2 15l-5-5 1.41-1.41L10 14.17l7.59-7.59L19 8l-9 9z" />
              </svg>
            </div>
            <h1 className="text-4xl font-bold text-white">VoiceDesk AI</h1>
          </div>

          {/* Headline */}
          <div className="max-w-2xl">
            <h2 className="text-5xl font-bold text-white mb-4">
              Your AI Receptionist, Available 24/7
            </h2>
            <p className="text-xl text-gray-400 mb-8">
              Let an intelligent AI answer your calls, book appointments, qualify leads, and grow your business — while you focus on what matters most.
            </p>
          </div>

          {/* CTA Buttons */}
          <div className="flex gap-4">
            <Link href="/auth/register">
              <Button size="lg" className="bg-blue-600 hover:bg-blue-700 text-white px-8 py-3 text-lg">
                Start Free Trial
              </Button>
            </Link>
            <Link href="/auth/login">
              <Button variant="outline" size="lg" className="border-gray-600 text-white hover:bg-slate-800 px-8 py-3 text-lg">
                Sign In
              </Button>
            </Link>
          </div>

          {/* Features Grid */}
          <div className="mt-16 grid grid-cols-1 md:grid-cols-3 gap-8 w-full">
            <div className="p-6 bg-slate-800 rounded-lg border border-slate-700">
              <div className="text-4xl mb-4">📞</div>
              <h3 className="text-white font-bold mb-2">Answer Calls 24/7</h3>
              <p className="text-gray-400">Never miss a call again. AI answers, transcribes, and routes calls intelligently.</p>
            </div>
            <div className="p-6 bg-slate-800 rounded-lg border border-slate-700">
              <div className="text-4xl mb-4">📅</div>
              <h3 className="text-white font-bold mb-2">Book Appointments</h3>
              <p className="text-gray-400">Customers schedule appointments directly with AI in natural conversation.</p>
            </div>
            <div className="p-6 bg-slate-800 rounded-lg border border-slate-700">
              <div className="text-4xl mb-4">🎯</div>
              <h3 className="text-white font-bold mb-2">Qualify Leads</h3>
              <p className="text-gray-400">AI automatically scores and routes qualified leads to your sales team.</p>
            </div>
          </div>

          {/* Footer */}
          <div className="mt-16 border-t border-slate-700 pt-8 w-full flex justify-center">
            <p className="text-gray-500 text-sm">
              © 2024 VoiceDesk AI. All rights reserved.
              {showLegalLinks && (
                <>
                  {' | '}
                  <Link href="/privacy" className="text-blue-500 hover:text-blue-400">
                    Privacy
                  </Link>
                  {' | '}
                  <Link href="/terms" className="text-blue-500 hover:text-blue-400">
                    Terms
                  </Link>
                </>
              )}
            </p>
          </div>
        </div>
      </div>
    </main>
  )
}
