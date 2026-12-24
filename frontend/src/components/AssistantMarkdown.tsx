import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'

const components: Components = {
  a: ({href, children}) => href
    ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
    : <span>{children}</span>,
  table: ({children}) => <div className="ai-markdown-table" tabIndex={0} role="region" aria-label="表格">
    <table>{children}</table>
  </div>,
}

export default function AssistantMarkdown({content}: {content: string}) {
  return <div className="ai-markdown">
    <ReactMarkdown remarkPlugins={[remarkGfm]} components={components} skipHtml
      disallowedElements={['img', 'input']}>
      {content}
    </ReactMarkdown>
  </div>
}
