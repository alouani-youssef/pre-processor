import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { StudioSpan } from '../../api/types'
import { AnnotatedText } from './AnnotatedText'

const colorOf = () => '#ff0000'
const sp = (type: string, start: number, end: number, value: string): StudioSpan => ({ type, value, start, end })

describe('AnnotatedText', () => {
  it('renders a single span as a highlight with a name tag', () => {
    const { container } = render(
      <AnnotatedText text="go to paris now" spans={[sp('destination', 6, 11, 'paris')]} labels={[]} colorOf={colorOf} />,
    )
    const hl = container.querySelector('[data-kind="highlight"]')
    expect(hl).not.toBeNull()
    expect(hl).toHaveTextContent('paris')
    expect(screen.getByText('destination')).toBeInTheDocument()
  })

  it('renders grouped spans as stacked underline layers', () => {
    const text = 'a'.repeat(26) + 'tomorrow at 8 PM'
    const { container } = render(
      <AnnotatedText
        text={text}
        spans={[sp('date', 26, 42, 'tomorrow'), sp('time', 26, 42, '8 PM')]}
        labels={[]}
        colorOf={colorOf}
      />,
    )
    expect(container.querySelectorAll('[data-kind="underline"]')).toHaveLength(2)
    expect(container.querySelector('[data-kind="highlight"]')).toBeNull()
    expect(screen.getByText('date')).toBeInTheDocument()
    expect(screen.getByText('time')).toBeInTheDocument()
  })

  it('offsets nested underlines by depth', () => {
    const { container } = render(
      <AnnotatedText
        text="0123456789"
        spans={[sp('outer', 0, 10, 'x'), sp('inner', 3, 5, 'y')]}
        labels={[]}
        colorOf={colorOf}
      />,
    )
    const pads = [...container.querySelectorAll<HTMLElement>('[data-kind="underline"]')].map((e) => e.style.paddingBottom)
    expect(new Set(pads)).toEqual(new Set(['1px', '4px']))
  })

  it('renders labels as chips', () => {
    render(
      <AnnotatedText
        text="hi"
        spans={[]}
        labels={[{ type: 'policy_topic', value: 'deposit' }]}
        colorOf={colorOf}
      />,
    )
    expect(screen.getByText('policy_topic: deposit')).toBeInTheDocument()
  })
})
