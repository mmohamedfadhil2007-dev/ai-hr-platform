
import { apiRequest, TOKEN_KEY, USER_KEY } from "./api";

export type User = {
  id: number;
  username: string;
  role: "admin" | "sales" | "authority";
};

type LoginResponse = {
  access_token: string;
  user: User;
};

export async function login(
  username: string,
  password: string
): Promise<User> {
  const response = await apiRequest<LoginResponse>(
    "/api/auth/login",
    {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }
  );

  localStorage.setItem(TOKEN_KEY, response.access_token);
  localStorage.setItem(USER_KEY, JSON.stringify(response.user));

  return response.user;
}

export function getStoredUser(): User | null {
  const savedUser = localStorage.getItem(USER_KEY);

  if (!savedUser) {
    return null;
  }

  try {
    return JSON.parse(savedUser) as User;
  } catch {
    localStorage.removeItem(USER_KEY);
    localStorage.removeItem(TOKEN_KEY);
    return null;
  }
}

export function logout(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}
