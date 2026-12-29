import { createContext, useContext } from 'react'

export const ReadyContext = createContext({ items: [], alerts: [], loading:true })
export function useReadyMeals() { return useContext(ReadyContext) }
