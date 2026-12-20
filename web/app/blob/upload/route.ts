import { handleUpload, type HandleUploadBody } from '@vercel/blob/client';

const MAX_PDF_BYTES = 25 * 1024 * 1024;

/**
 * Hosted deployments only. The browser uploads PDFs straight to the Vercel Blob
 * store (a serverless function cannot accept a body that large); this route
 * hands out the short-lived permission to do so.
 */
export async function POST(request: Request): Promise<Response> {
  const body = (await request.json()) as HandleUploadBody;
  try {
    const result = await handleUpload({
      body,
      request,
      onBeforeGenerateToken: async () => ({
        allowedContentTypes: ['application/pdf'],
        maximumSizeInBytes: MAX_PDF_BYTES,
        addRandomSuffix: true,
      }),
      // Nothing to do here: the browser passes the file's link to the API itself.
      onUploadCompleted: async () => {},
    });
    return Response.json(result);
  } catch (error) {
    return Response.json({ error: (error as Error).message }, { status: 400 });
  }
}
