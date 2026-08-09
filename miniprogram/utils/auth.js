const TOKEN_KEY = 'token'

export const getToken = () => uni.getStorageSync(TOKEN_KEY) || ''

export const setToken = (token) => {
  uni.setStorageSync(TOKEN_KEY, token)
}

export const removeToken = () => {
  uni.removeStorageSync(TOKEN_KEY)
}

export const isLoggedIn = () => !!getToken()

// 微信登录流程
export const wxLogin = async () => {
  try {
    const loginRes = await uni.login({ provider: 'weixin' })
    const code = loginRes.code
    if (!code) throw new Error('wx.login 失败')

    const { miniprogramLogin } = await import('../api/index.js')
    const data = await miniprogramLogin(code)
    const token = data.access_token || data.token
    setToken(token)
    return token
  } catch (err) {
    console.error('登录失败', err)
    throw err
  }
}
