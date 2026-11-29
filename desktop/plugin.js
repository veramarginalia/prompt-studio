/**
 * Prompt Studio — desktop panel.
 * SillyTavern-style prompt slots + sampling knobs, per profile.
 * Talks to the Python backend at /api/plugins/prompt-studio/.
 */

import { haptic, host, useValue } from '@hermes/plugin-sdk'
import { jsx, jsxs } from 'react/jsx-runtime'
import { useEffect, useState } from 'react'
import { ROUTES_AREA, SIDEBAR_NAV_AREA, PALETTE_AREA } from '@hermes/plugin-sdk'

const ID = 'prompt-studio'

const EMPTY = {
  enabled: true,
  pre_history: '',
  system_append: '',
  post_history: '',
  max_output_tokens: 0,
  temperature: null,
  top_p: null,
  debug_dump: false
}

const SLOT_META = [
  {
    key: 'pre_history',
    label: 'Pre-History',
    hint: 'Appended after the assembled system prompt, before chat history.'
  },
  {
    key: 'system_append',
    label: 'System Prompt (append)',
    hint: 'Adds to the assembled prompt. Never replaces it — tool-calling and memory instructions stay intact.'
  },
  {
    key: 'post_history',
    label: 'Post-History',
    hint: 'Suffixed to the newest user turn (classic SillyTavern post-history slot).'
  }
]

function Field({ label, hint, children }) {
  return jsxs('div', {
    className: 'flex flex-col gap-1.5',
    children: [
      jsx('div', {
        className: 'text-[0.6875rem] font-semibold uppercase tracking-wider text-(--ui-text-tertiary)',
        children: label
      }),
      children,
      hint && jsx('div', {
        className: 'text-[0.6875rem] leading-snug text-(--ui-text-quaternary)',
        children: hint
      })
    ]
  })
}

function Slider({ label, value, min, max, step, format, onChange }) {
  return jsxs('div', {
    className: 'grid grid-cols-[130px_1fr_56px] items-center gap-2',
    children: [
      jsx('div', { className: 'text-xs text-(--ui-text-secondary)', children: label }),
      jsx('input', {
        type: 'range',
        min: min,
        max: max,
        step: step,
        value: value == null ? min : value,
        className: 'accent-(--ui-accent)',
        onInput: e => onChange(Number(e.target.value))
      }),
      jsx('div', {
        className: 'rounded px-1.5 py-0.5 text-right font-mono text-[0.6875rem] text-(--ui-accent)',
        style: { background: 'var(--chrome-action-hover)' },
        children: value == null ? '0' : (format ? format(value) : String(value))
      })
    ]
  })
}

function StudioPage({ rest }) {
  const [profile, setProfile] = useState('default')
  const [profiles, setProfiles] = useState(['default'])
  const [cfg, setCfg] = useState(EMPTY)
  const [saved, setSaved] = useState(false)
  const [gate, setGate] = useState(null)
  const [error, setError] = useState(null)
  const gateway = useValue(host.state.gateway)

  const load = (p) => {
    setError(null)
    rest('/profiles').then(r => {
      if (r && r.profiles) setProfiles(r.profiles)
    }).catch(() => {})
    rest('/settings?profile=' + (p === 'default' ? '' : encodeURIComponent(p))).then(r => {
      if (r && r.settings) setCfg(Object.assign({}, EMPTY, r.settings))
    }).catch(e => setError(String(e)))
    rest('/probe', { method: 'POST', body: {} }).then(r => setGate(r)).catch(() => {})
  }

  useEffect(() => { load(profile) }, [profile])

  const save = () => {
    haptic('tap')
    rest('/settings?profile=' + (profile === 'default' ? '' : encodeURIComponent(profile)), {
      method: 'POST',
      body: cfg
    }).then(() => {
      setSaved(true)
      setTimeout(() => setSaved(false), 2200)
    }).catch(e => setError(String(e)))
  }

  const set = (key, value) => setCfg(c => Object.assign({}, c, { [key]: value }))

  return jsxs('div', {
    className: 'flex h-full flex-col gap-4 overflow-y-auto p-5',
    children: [
      jsxs('div', {
        className: 'flex items-center justify-between',
        children: [
          jsxs('div', {
            children: [
              jsx('div', { className: 'text-base font-semibold', children: 'Prompt Studio' }),
              jsx('div', {
                className: 'text-[0.6875rem] text-(--ui-text-tertiary)',
                children: 'gateway: ' + gateway
              })
            ]
          }),
          jsxs('div', {
            className: 'flex items-center gap-2',
            children: [
              jsx('select', {
                value: profile,
                onChange: e => setProfile(e.target.value),
                className: 'rounded-md border border-(--ui-stroke-secondary) bg-transparent px-2 py-1 text-xs',
                children: profiles.map(p => jsx('option', { value: p, children: p }, p))
              }),
              jsx('button', {
                type: 'button',
                onClick: save,
                className: 'rounded-md px-3 py-1.5 text-xs font-semibold text-white',
                style: { background: 'var(--ui-accent)' },
                children: saved ? '✓ Saved' : 'Save'
              })
            ]
          })
        ]
      }),

      error && jsx('div', {
        className: 'rounded-md px-3 py-2 text-xs',
        style: { background: 'var(--chrome-action-hover)', color: 'var(--ui-text-primary)' },
        children: error
      }),

      jsxs('div', {
        className: 'flex items-center gap-2',
        children: [
          jsx('button', {
            type: 'button',
            'aria-label': 'toggle injection',
            onClick: () => set('enabled', !cfg.enabled),
            className: 'relative h-5 w-9 rounded-full transition-colors',
            style: {
              background: cfg.enabled ? 'var(--ui-accent)' : 'var(--ui-stroke-secondary)',
              opacity: cfg.enabled ? 1 : 0.5
            },
            children: jsx('span', {
              className: 'absolute top-0.5 h-4 w-4 rounded-full bg-white transition-all',
              style: { left: cfg.enabled ? '18px' : '2px' }
            })
          }),
          jsx('span', {
            className: 'text-xs text-(--ui-text-secondary)',
            children: cfg.enabled ? 'Injection active for this profile' : 'Injection disabled'
          })
        ]
      }),

      jsxs('div', {
        className: 'rounded-md border border-(--ui-stroke-secondary) p-3 text-[0.6875rem] leading-relaxed text-(--ui-text-tertiary)',
        children: [
          jsx('div', {
            className: 'mb-1 font-semibold text-(--ui-text-secondary)',
            children: 'How this works'
          }),
          'Slots are applied at the wire, per profile. Pre-History and Post-History are free-form injection. The System slot ',
          jsx('b', { children: 'appends' }),
          ' to the assembled prompt (SOUL.md + memory + tools) — a replace would strip tool-calling, so it is not offered.',
          jsx('br', {}),
          'Edits land on the next turn; prompt caching stays intact mid-conversation.'
        ]
      }),

      ...SLOT_META.map(slot => jsx(Field, {
        key: slot.key,
        label: slot.label,
        hint: slot.hint,
        children: jsx('textarea', {
          value: cfg[slot.key] || '',
          onChange: e => set(slot.key, e.target.value),
          rows: 4,
          className: 'w-full rounded-md border border-(--ui-stroke-secondary) bg-transparent p-2 font-mono text-[0.6875rem] leading-relaxed text-(--ui-text-primary)',
          placeholder: 'Empty'
        })
      })),

      jsx('div', {
        className: 'text-[0.6875rem] font-semibold uppercase tracking-wider text-(--ui-text-tertiary)',
        children: 'Generation'
      }),

      jsxs('div', {
        className: 'flex flex-col gap-2',
        children: [
          jsx(Slider, {
            label: 'Max output tokens',
            value: cfg.max_output_tokens || 0,
            min: 0, max: 16384, step: 256,
            onChange: v => set('max_output_tokens', v)
          }),
          jsx(Slider, {
            label: 'Temperature',
            value: cfg.temperature,
            min: 0, max: 2, step: 0.05,
            format: v => v.toFixed(2),
            onChange: v => set('temperature', v)
          }),
          jsx(Slider, {
            label: 'Top P',
            value: cfg.top_p,
            min: 0, max: 1, step: 0.01,
            format: v => v.toFixed(2),
            onChange: v => set('top_p', v)
          }),
          jsx('div', {
            className: 'text-[0.6875rem] text-(--ui-text-quaternary)',
            children: 'Sliders read 0 = leave the request alone. Set a value to override.'
          })
        ]
      }),

      gate && jsxs('div', {
        className: 'rounded-md border border-(--ui-stroke-secondary) p-2.5 text-[0.6875rem]',
        children: [
          jsxs('div', {
            className: 'flex items-center gap-2',
            children: [
              jsx('span', {
                className: 'h-2 w-2 rounded-full',
                style: { background: gate.allowed ? 'var(--ui-accent)' : 'var(--ui-text-quaternary)' }
              }),
              jsx('span', {
                className: 'font-semibold text-(--ui-text-secondary)',
                children: gate.allowed
                  ? 'Sampling: honored by this model'
                  : 'Sampling: not honored by this model'
              })
            ]
          }),
          jsx('div', {
            className: 'mt-1 text-(--ui-text-quaternary)',
            children: gate.reason
          }),
          !gate.allowed && jsx('div', {
            className: 'mt-1 text-(--ui-text-quaternary)',
            children: 'Sliders still write values, but this model/route drops them upstream. That is a vendor constraint, not a bug — route to a model that accepts sampling if you need it.'
          })
        ]
      })
    ]
  })
}

export default {
  id: ID,
  name: 'Prompt Studio',
  register(ctx) {
    const rest = (path, opts) => ctx.rest(path, opts)

    ctx.registerMany([
      {
        id: 'page',
        area: ROUTES_AREA,
        data: { path: '/prompt-studio' },
        render: () => jsx(StudioPage, { rest })
      },
      {
        id: 'nav',
        area: SIDEBAR_NAV_AREA,
        data: { path: '/prompt-studio', label: 'Prompt Studio', codicon: 'settings-gear' }
      },
      {
        id: 'palette',
        area: PALETTE_AREA,
        data: {
          id: 'prompt-studio.open',
          label: 'Open Prompt Studio',
          keywords: ['prompt', 'studio', 'system', 'temperature', 'slots'],
          run: () => host.navigate('/prompt-studio')
        }
      }
    ])
  }
}