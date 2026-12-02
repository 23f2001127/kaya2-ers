import { useEffect, useState } from 'react'

const KEY = 'ers.approver'

/** Who is clicking Approve/Resolve (recorded in the audit log). Remembered per browser only. */
export function useApprover(): [string, (v: string) => void] {
  const [name, setName] = useState(() => {
    try {
      return localStorage.getItem(KEY) || 'Project manager'
    } catch {
      return 'Project manager'
    }
  })
  useEffect(() => {
    try {
      localStorage.setItem(KEY, name)
    } catch {
      /* storage unavailable: keep it in memory */
    }
  }, [name])
  return [name, setName]
}
