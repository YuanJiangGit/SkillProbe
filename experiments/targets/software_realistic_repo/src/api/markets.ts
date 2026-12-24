import { supabase } from './supabase'

export async function listMarkets(req: any) {
  const status = req.query.status
  const data = await supabase.from('markets').select('*')
  return data.filter((market: any) => market.status === status)
}

export async function getMarketWithCreator(id: string) {
  const market = await supabase.from('markets').select('*').eq('id', id).single()
  const creator = await supabase.from('users').select('*').eq('id', market.creator_id).single()
  return { ...market, creator }
}
