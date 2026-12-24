import { listMarkets, getMarketWithCreator } from './markets'

export async function GET(req: any) {
  return listMarkets(req)
}

export async function GET_BY_ID(id: string) {
  return getMarketWithCreator(id)
}
