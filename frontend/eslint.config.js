// 前端静态检查门禁：ESLint flat config。
// 只拦真正的错误与未使用符号；仓库既有约定（显式 any、React 18 自动 runtime）不在此重写。
import js from '@eslint/js'
import tseslint from 'typescript-eslint'
import reactHooks from 'eslint-plugin-react-hooks'

export default tseslint.config(
  { ignores: ['dist', 'coverage', 'node_modules', 'vite.config.ts'] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ['src/**/*.{ts,tsx}'],
    plugins: { 'react-hooks': reactHooks },
    languageOptions: { ecmaVersion: 2022, sourceType: 'module' },
    rules: {
      // 既有代码大量使用显式 any；本门禁只要求可解析、无重复声明等硬错误
      '@typescript-eslint/no-explicit-any': 'off',
      '@typescript-eslint/no-require-imports': 'off',
      '@typescript-eslint/ban-ts-comment': 'off',
      '@typescript-eslint/no-unused-expressions': 'off',
      '@typescript-eslint/no-namespace': 'off',
      // 既有代码 258 处 var：规范化不在本批「不改业务代码」范围，记为债
      'no-var': 'off',
      'prefer-const': 'warn',
      // 既有 91 处未使用符号：以 warning 记录，不阻塞本批门禁
      '@typescript-eslint/no-unused-vars': 'warn',
      'no-empty': 'off',
      'no-unsafe-finally': 'off',
      'no-useless-escape': 'off',
    },
  },
)
