import { renderPage } from './test-utils'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import KnowledgeBasePage from '@/app/dashboard/knowledge-base/page'

const mockGet = jest.fn()
const mockPost = jest.fn()
const mockDelete = jest.fn()
const mockAgentsGet = jest.fn()

// The agents picker loads from its own endpoint, so it never consumes the document-list responses queued per test.
jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: {
      get: (url: string, ...rest: unknown[]) =>
        url === '/v1/auth/me' ? Promise.resolve({ data: { role: 'tenant_owner' } }) : url.startsWith('/v1/agents') ? mockAgentsGet(url, ...rest) : mockGet(url, ...rest),
      post: (...args: unknown[]) => mockPost(...args),
      delete: (...args: unknown[]) => mockDelete(...args),
    },
  }
})

const rejectWith = (detail: string) => Promise.reject({ response: { data: { detail } } })

const doc = (overrides: Partial<Record<string, unknown>> = {}) => ({
  id: 'd1',
  title: 'Opening hours',
  document_type: 'faq',
  source_url: null,
  is_indexed: true,
  tags: [],
  ai_agent_id: null,
  created_at: '2026-01-15T10:00:00Z',
  ...overrides,
})

const listResponse = (items: unknown[], total = items.length, page = 1) => ({
  data: { total, page, page_size: 20, items },
})

const AGENTS = { data: { items: [{ id: 'a1', name: 'Front Desk' }, { id: 'a2', name: 'After Hours' }] } }

const selectFile = (file: File) => {
  const input = document.getElementById('kb-file') as HTMLInputElement
  fireEvent.change(input, { target: { files: [file] } })
}

const fillTitle = (value: string) => fireEvent.change(screen.getByLabelText('Title'), { target: { value } })
const fillContent = (value: string) => fireEvent.change(screen.getByLabelText('Document text'), { target: { value } })
const submitUpload = () => fireEvent.click(screen.getByRole('button', { name: 'Upload document' }))

const openDeleteDialog = async (title: string) => {
  const row = screen.getByText(title).closest('tr') as HTMLElement
  fireEvent.click(within(row).getByRole('button', { name: 'Delete' }))
  return screen.getByRole('dialog')
}

beforeEach(() => {
  mockGet.mockReset()
  mockPost.mockReset()
  mockDelete.mockReset()
  mockAgentsGet.mockReset()
  mockAgentsGet.mockResolvedValue(AGENTS)
})

describe('knowledge base page', () => {
  it('shows a loading state while documents load', async () => {
    mockGet.mockReturnValue(new Promise(() => {}))
    mockAgentsGet.mockReturnValue(new Promise(() => {}))
    await renderPage(<KnowledgeBasePage />)
    expect(screen.getByText('Loading documents...')).toBeInTheDocument()
  })

  it('lists documents with title, type, linked agent, indexed state, source url and created date', async () => {
    mockGet.mockResolvedValue(
      listResponse([
        doc({ ai_agent_id: 'a1' }),
        doc({ id: 'd2', title: 'Pricing page', document_type: 'website', source_url: 'https://example.com/pricing', is_indexed: false, created_at: 'not-a-date' }),
      ]),
    )
    await renderPage(<KnowledgeBasePage />)

    expect(await screen.findByText('Opening hours')).toBeInTheDocument()
    expect(screen.getByText('Pricing page')).toBeInTheDocument()
    expect(screen.getByText('https://example.com/pricing')).toBeInTheDocument()
    expect(screen.getByText('faq')).toBeInTheDocument()
    expect(screen.getByText('website')).toBeInTheDocument()
    const table = screen.getByRole('table')
    expect(within(table).getByText('Front Desk')).toBeInTheDocument()
    expect(within(table).getByText('All agents')).toBeInTheDocument()
    expect(screen.getByText('Yes')).toBeInTheDocument()
    expect(screen.getByText('Pending')).toBeInTheDocument()
    expect(screen.getByText(new Date('2026-01-15T10:00:00Z').toLocaleDateString())).toBeInTheDocument()
    expect(screen.getByText('Page 1 of 1 (2 total)')).toBeInTheDocument()
    expect(mockGet).toHaveBeenCalledWith('/v1/knowledge-base?page=1&page_size=20')
    expect(mockAgentsGet).toHaveBeenCalledWith('/v1/agents?page=1&page_size=100')
  })

  it('shows an unknown-agent label when a document is linked to an agent that is no longer listed', async () => {
    mockGet.mockResolvedValue(listResponse([doc({ ai_agent_id: 'gone' })]))
    await renderPage(<KnowledgeBasePage />)

    expect(await screen.findByText('Unknown agent')).toBeInTheDocument()
  })

  it('still lists documents when the agents list cannot be loaded', async () => {
    mockGet.mockResolvedValue(listResponse([doc({ ai_agent_id: 'a1' })]))
    mockAgentsGet.mockRejectedValue(new Error('down'))
    await renderPage(<KnowledgeBasePage />)

    expect(await screen.findByText('Opening hours')).toBeInTheDocument()
    expect(within(screen.getByRole('table')).getByText('Unknown agent')).toBeInTheDocument()
  })

  it('shows the empty state when there are no documents', async () => {
    mockGet.mockResolvedValue(listResponse([]))
    await renderPage(<KnowledgeBasePage />)
    expect(await screen.findByText('No documents yet. Upload one to get started.')).toBeInTheDocument()
  })

  it('shows the server error and retries the load', async () => {
    mockGet.mockImplementationOnce(() => rejectWith('Database unavailable'))
    await renderPage(<KnowledgeBasePage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Database unavailable')

    mockGet.mockResolvedValueOnce(listResponse([doc()]))
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Opening hours')).toBeInTheDocument()
  })

  it('falls back to a generic message when the list request has no server detail', async () => {
    mockGet.mockRejectedValueOnce({})
    await renderPage(<KnowledgeBasePage />)
    expect(await screen.findByText('Could not load knowledge base documents.')).toBeInTheDocument()
  })

  it('uses the readable network error message when no response is returned', async () => {
    mockGet.mockRejectedValueOnce(new Error('Network Error'))
    await renderPage(<KnowledgeBasePage />)
    expect(await screen.findByText('Network Error')).toBeInTheDocument()
  })

  it('pasted text is saved as JSON with the chosen linked agent', async () => {
    mockGet
      .mockResolvedValueOnce(listResponse([]))
      .mockResolvedValueOnce(listResponse([doc({ title: 'Hours', ai_agent_id: 'a2' })]))
    mockPost.mockResolvedValue({ data: doc({ title: 'Hours' }) })
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('No documents yet. Upload one to get started.')
    await screen.findByRole('option', { name: 'After Hours' })

    fillTitle('Hours')
    fireEvent.change(screen.getByLabelText('Document type'), { target: { value: 'faq' } })
    fillContent('We open at 9am.')
    fireEvent.change(screen.getByLabelText('Source URL (optional)'), { target: { value: 'https://example.com' } })
    fireEvent.change(screen.getByLabelText('Linked AI agent'), { target: { value: 'a2' } })
    submitUpload()

    expect(await screen.findByText('"Hours" was added to the knowledge base.')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/knowledge-base', {
      title: 'Hours',
      document_type: 'faq',
      content: 'We open at 9am.',
      source_url: 'https://example.com',
      ai_agent_id: 'a2',
    })
    expect(await screen.findByText('Hours')).toBeInTheDocument()
    expect((screen.getByLabelText('Title') as HTMLInputElement).value).toBe('')
    expect((screen.getByLabelText('Document text') as HTMLTextAreaElement).value).toBe('')
    expect((screen.getByLabelText('Linked AI agent') as HTMLSelectElement).value).toBe('')
  })

  it('uploads a file to the server with its title and linked agent and reports the extraction', async () => {
    mockGet
      .mockResolvedValueOnce(listResponse([]))
      .mockResolvedValueOnce(listResponse([doc({ title: 'Handbook' })]))
    mockPost.mockResolvedValue({ data: doc({ title: 'Handbook' }) })
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('No documents yet. Upload one to get started.')
    await screen.findByRole('option', { name: 'Front Desk' })

    const file = new File(['%PDF'], 'handbook.pdf', { type: 'application/pdf' })
    selectFile(file)
    expect(await screen.findByText(/handbook\.pdf\. The file type is detected/)).toBeInTheDocument()
    expect(screen.queryByLabelText('Document text')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Document type')).not.toBeInTheDocument()

    fillTitle('Handbook')
    fireEvent.change(screen.getByLabelText('Linked AI agent'), { target: { value: 'a1' } })
    submitUpload()

    expect(await screen.findByText('"Handbook" was uploaded and its text was extracted.')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledTimes(1)
    const [url, body] = mockPost.mock.calls[0]
    expect(url).toBe('/v1/knowledge-base/upload')
    expect(body).toBeInstanceOf(FormData)
    expect((body as FormData).get('file')).toBeInstanceOf(File)
    expect(((body as FormData).get('file') as File).name).toBe('handbook.pdf')
    expect((body as FormData).get('title')).toBe('Handbook')
    expect((body as FormData).get('ai_agent_id')).toBe('a1')
    expect(await screen.findByText('Handbook')).toBeInTheDocument()
  })

  it('uploads a file without a title or agent, leaving the server to name it from the file', async () => {
    mockGet.mockResolvedValue(listResponse([]))
    mockPost.mockResolvedValue({ data: doc() })
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('No documents yet. Upload one to get started.')

    selectFile(new File(['# Notes'], 'notes.md', { type: 'text/markdown' }))
    submitUpload()

    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    const body = mockPost.mock.calls[0][1] as FormData
    expect(body.has('title')).toBe(false)
    expect(body.has('ai_agent_id')).toBe(false)
    expect(await screen.findByText('"notes.md" was uploaded and its text was extracted.')).toBeInTheDocument()
  })

  it('returns to the text fields when the chosen file is cleared', async () => {
    mockGet.mockResolvedValue(listResponse([]))
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('No documents yet. Upload one to get started.')

    selectFile(new File(['x'], 'a.txt', { type: 'text/plain' }))
    expect(screen.queryByLabelText('Document text')).not.toBeInTheDocument()

    fireEvent.change(document.getElementById('kb-file') as HTMLInputElement, { target: { files: [] } })
    expect(screen.getByLabelText('Document text')).toBeInTheDocument()
  })

  it('refuses to send a file when pasted text is still entered', async () => {
    mockGet.mockResolvedValue(listResponse([]))
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('No documents yet. Upload one to get started.')

    fillTitle('Both')
    fillContent('pasted text')
    selectFile(new File(['x'], 'a.txt', { type: 'text/plain' }))
    submitUpload()

    expect(await screen.findByText('Choose either a file or pasted text, not both.')).toBeInTheDocument()
    expect(mockPost).not.toHaveBeenCalled()
  })

  it('shows the server message when a file is rejected and keeps the form', async () => {
    mockGet.mockResolvedValue(listResponse([]))
    mockPost.mockImplementationOnce(() => rejectWith('The PDF file could not be read. Check that it is not damaged.'))
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('No documents yet. Upload one to get started.')

    selectFile(new File(['bad'], 'bad.pdf', { type: 'application/pdf' }))
    submitUpload()

    expect(await screen.findByText('The PDF file could not be read. Check that it is not damaged.')).toBeInTheDocument()
    expect(screen.queryByText(/was uploaded/)).not.toBeInTheDocument()
  })

  it('shows the uploading state while the request is in flight', async () => {
    mockGet.mockResolvedValue(listResponse([]))
    mockPost.mockReturnValue(new Promise(() => {}))
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('No documents yet. Upload one to get started.')

    fillTitle('Hours')
    fillContent('We open at 9am.')
    submitUpload()
    expect(await screen.findByRole('button', { name: 'Uploading...' })).toBeDisabled()
  })

  it('returns to page 1 after upload when another page was open', async () => {
    mockGet
      .mockResolvedValueOnce(listResponse([doc()], 25))
      .mockResolvedValueOnce(listResponse([doc({ id: 'p2', title: 'Second page doc' })], 25, 2))
      .mockResolvedValueOnce(listResponse([doc()], 26))
    mockPost.mockResolvedValue({ data: {} })
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('Page 1 of 2 (25 total)')

    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await screen.findByText('Second page doc')
    expect(screen.getByText('Page 2 of 2 (25 total)')).toBeInTheDocument()
    fillTitle('New')
    fillContent('Body')
    submitUpload()

    await waitFor(() => expect(mockGet).toHaveBeenLastCalledWith('/v1/knowledge-base?page=1&page_size=20'))
    expect(await screen.findByText('"New" was added to the knowledge base.')).toBeInTheDocument()
  })

  it('shows the server message when the upload is rejected', async () => {
    mockGet.mockResolvedValue(listResponse([]))
    mockPost.mockImplementationOnce(() => rejectWith('Only workspace admins can add documents'))
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('No documents yet. Upload one to get started.')

    fillTitle('Hours')
    fillContent('We open at 9am.')
    submitUpload()

    expect(await screen.findByText('Only workspace admins can add documents')).toBeInTheDocument()
    expect(screen.queryByText(/was added to the knowledge base/)).not.toBeInTheDocument()
  })

  it('falls back to a generic upload error when the server gives no detail', async () => {
    mockGet.mockResolvedValue(listResponse([]))
    mockPost.mockRejectedValueOnce(new Error('boom'))
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('No documents yet. Upload one to get started.')

    fillTitle('Hours')
    fillContent('We open at 9am.')
    submitUpload()
    expect(await screen.findByText('boom')).toBeInTheDocument()
  })

  it('validates the title before sending', async () => {
    mockGet.mockResolvedValue(listResponse([]))
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('No documents yet. Upload one to get started.')

    fillContent('Body')
    submitUpload()
    expect(await screen.findByText('Enter a title for the document.')).toBeInTheDocument()
    expect(mockPost).not.toHaveBeenCalled()
  })

  it('requires document text for non-website documents', async () => {
    mockGet.mockResolvedValue(listResponse([]))
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('No documents yet. Upload one to get started.')

    fillTitle('Hours')
    submitUpload()
    expect(await screen.findByText('Enter the document text or choose a file.')).toBeInTheDocument()
    expect(mockPost).not.toHaveBeenCalled()
  })

  it('requires a URL for website documents and sends it without empty content', async () => {
    mockGet.mockResolvedValue(listResponse([]))
    mockPost.mockResolvedValue({ data: {} })
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('No documents yet. Upload one to get started.')

    fireEvent.change(screen.getByLabelText('Document type'), { target: { value: 'website' } })
    fillTitle('Site')
    submitUpload()
    expect(await screen.findByText('Enter the website URL to index.')).toBeInTheDocument()
    expect(mockPost).not.toHaveBeenCalled()

    fireEvent.change(screen.getByLabelText('Source URL (optional)'), { target: { value: '  https://example.com  ' } })
    submitUpload()
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/v1/knowledge-base', {
      title: 'Site',
      document_type: 'website',
      source_url: 'https://example.com',
    }))
  })

  it('opens a confirmation dialog for deletion and removes the document on confirm', async () => {
    mockGet
      .mockResolvedValueOnce(listResponse([doc(), doc({ id: 'd2', title: 'Pricing' })]))
      .mockResolvedValueOnce(listResponse([doc({ id: 'd2', title: 'Pricing' })]))
    mockDelete.mockResolvedValue({ data: { status: 'deleted' } })
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('Opening hours')

    const dialog = await openDeleteDialog('Opening hours')
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    expect(within(dialog).getByText('Delete document?')).toBeInTheDocument()
    expect(within(dialog).getByText(/"Opening hours" will be removed/)).toBeInTheDocument()
    expect(mockDelete).not.toHaveBeenCalled()

    fireEvent.click(within(dialog).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(mockDelete).toHaveBeenCalledWith('/v1/knowledge-base/d1'))
    await waitFor(() => expect(screen.queryByText('Opening hours')).not.toBeInTheDocument())
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByText('Pricing')).toBeInTheDocument()
  })

  it('cancels a pending delete without calling the API', async () => {
    mockGet.mockResolvedValue(listResponse([doc()]))
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('Opening hours')

    const dialog = await openDeleteDialog('Opening hours')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(mockDelete).not.toHaveBeenCalled()
  })

  it('closes the delete dialog with the Escape key', async () => {
    mockGet.mockResolvedValue(listResponse([doc()]))
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('Opening hours')

    await openDeleteDialog('Opening hours')
    fireEvent.keyDown(window, { key: 'Escape' })

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(mockDelete).not.toHaveBeenCalled()
  })

  it('ignores other keys while the delete dialog is open', async () => {
    mockGet.mockResolvedValue(listResponse([doc()]))
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('Opening hours')

    await openDeleteDialog('Opening hours')
    fireEvent.keyDown(window, { key: 'Enter' })

    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('shows the server message when delete fails and keeps the document', async () => {
    mockGet.mockResolvedValue(listResponse([doc()]))
    mockDelete.mockImplementationOnce(() => rejectWith('Document not found'))
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('Opening hours')

    const dialog = await openDeleteDialog('Opening hours')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Delete' }))

    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('Document not found')
    expect(screen.getByText('Opening hours')).toBeInTheDocument()
  })

  it('shows Deleting while the delete request is in flight', async () => {
    mockGet.mockResolvedValue(listResponse([doc()]))
    mockDelete.mockReturnValue(new Promise(() => {}))
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('Opening hours')

    const dialog = await openDeleteDialog('Opening hours')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Delete' }))

    expect(await within(dialog).findByRole('button', { name: 'Deleting...' })).toBeDisabled()
    expect(within(dialog).getByRole('button', { name: 'Cancel' })).toBeDisabled()
  })

  it('falls back to a generic delete error and clears it when the dialog is dismissed', async () => {
    mockGet.mockResolvedValue(listResponse([doc()]))
    mockDelete.mockRejectedValueOnce({})
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('Opening hours')

    const dialog = await openDeleteDialog('Opening hours')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Delete' }))
    expect(await within(screen.getByRole('dialog')).findByText('Could not delete the document.')).toBeInTheDocument()

    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByText('Could not delete the document.')).not.toBeInTheDocument()
  })

  it('moves back a page when the last document on a later page is deleted', async () => {
    mockGet
      .mockResolvedValueOnce(listResponse([doc()], 21))
      .mockResolvedValueOnce(listResponse([doc({ id: 'x', title: 'Lone item' })], 21, 2))
      .mockResolvedValueOnce(listResponse([doc()], 20))
    mockDelete.mockResolvedValue({ data: {} })
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('Page 1 of 2 (21 total)')

    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await screen.findByText('Lone item')
    const dialog = await openDeleteDialog('Lone item')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Delete' }))

    await waitFor(() => expect(mockGet).toHaveBeenLastCalledWith('/v1/knowledge-base?page=1&page_size=20'))
    expect(await screen.findByText('Opening hours')).toBeInTheDocument()
  })

  it('pages forward and backward through documents', async () => {
    mockGet
      .mockResolvedValueOnce(listResponse([doc()], 30))
      .mockResolvedValueOnce(listResponse([doc({ id: 'p2', title: 'Second page doc' })], 30, 2))
      .mockResolvedValueOnce(listResponse([doc()], 30))
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('Page 1 of 2 (30 total)')

    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByText('Second page doc')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()

    fireEvent.click(screen.getByRole('button', { name: 'Previous' }))
    expect(await screen.findByText('Opening hours')).toBeInTheDocument()
    expect(mockGet).toHaveBeenLastCalledWith('/v1/knowledge-base?page=1&page_size=20')
  })

  it('treats a missing items array and missing total as empty', async () => {
    mockGet.mockResolvedValueOnce({ data: { total: 0, page: 1, page_size: 20 } })
    await renderPage(<KnowledgeBasePage />)
    expect(await screen.findByText('No documents yet. Upload one to get started.')).toBeInTheDocument()
  })

  it('treats a missing agents array as no agents to choose from', async () => {
    mockGet.mockResolvedValue(listResponse([]))
    mockAgentsGet.mockResolvedValueOnce({ data: {} })
    await renderPage(<KnowledgeBasePage />)
    await screen.findByText('No documents yet. Upload one to get started.')

    const picker = screen.getByLabelText('Linked AI agent') as HTMLSelectElement
    expect(picker.options).toHaveLength(1)
    expect(picker.options[0]).toHaveTextContent('All agents')
  })
})
