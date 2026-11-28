export class ApiError extends Error {
  status: number | undefined
  constructor(message: string, status?: number) {
    super(message)
    this.status = status
  }
}

export const isUnauthorized = (error: unknown) =>
  error instanceof ApiError && error.status === 401

export const isNotFound = (error: unknown) =>
  error instanceof ApiError && error.status === 404
